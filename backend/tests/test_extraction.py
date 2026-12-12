"""Tests du service d'extraction PDF / DOCX (SA-44).

Aucune base de données ni réseau : les fichiers de test sont générés à la
volée (python-docx pour DOCX, reportlab pour PDF). Compatible pytest et
`python -m unittest`.
"""
import io
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml

from app.services.extraction import (
    CodeAvertissement as Code, ConfigExtraction, Severite, StatutExtraction as Statut,
    extraire_document,
)
from app.services.extraction import ocr as ocr_mod
from app.services.extraction.text_utils import (
    detecter_puce, est_titre_plausible, joindre_lignes, nettoyer_texte,
    proportion_scripts, ratio_illisible,
)

try:
    from PIL import Image
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib import colors
    HAS_REPORTLAB = True
except ImportError:  # pragma: no cover
    HAS_REPORTLAB = False

W, H = A4 if HAS_REPORTLAB else (595.27, 841.89)
SANS_OCR = ConfigExtraction(ocr_active=False)


def _ocr_pret() -> bool:
    cmd = ocr_mod.trouver_tesseract()
    return bool(cmd) and "eng" in ocr_mod.langues_installees(cmd)


HAS_OCR = HAS_REPORTLAB and _ocr_pret()

LOREM = ("Les étudiants suivent des cours théoriques et des travaux pratiques "
         "encadrés par des enseignants permanents et des professionnels du secteur.")


def codes(doc):
    return [a.code for a in doc.avertissements]


# ---------------------------------------------------------------- DOCX ----
def docx_bytes(construire):
    d = Document()
    construire(d)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


class TestDocx(unittest.TestCase):
    def test_titres_sections_listes_tableaux(self):
        def build(d):
            d.add_heading("Licences", 1)
            d.add_paragraph("Présentation générale des licences. " + LOREM)
            d.add_heading("Génie logiciel", 2)
            d.add_paragraph("Programme de la licence. " + LOREM)
            d.add_paragraph("Algorithmique", style="List Bullet")
            d.add_paragraph("Bases de données", style="List Bullet")
            t = d.add_table(rows=2, cols=2)
            t.cell(0, 0).text, t.cell(0, 1).text = "Semestre", "Matières"
            t.cell(1, 0).text, t.cell(1, 1).text = "S1", "Maths"
            d.add_heading("Débouchés", 2)
            d.add_paragraph("Développeur, architecte logiciel, chef de projet. " + LOREM)
            d.add_heading("Ingénierie", 1)
            d.add_paragraph("Cycle ingénieur en cinq ans. " + LOREM)

        r = extraire_document(docx_bytes(build), "brochure.docx")
        self.assertEqual(r.statut, Statut.OK)
        self.assertEqual(r.format, "docx")
        self.assertEqual(
            [(s.niveau, s.chemin) for s in r.sections],
            [(1, ["Licences"]), (2, ["Licences", "Génie logiciel"]),
             (2, ["Licences", "Débouchés"]), (1, ["Ingénierie"])],
        )
        logiciel = r.sections[1].texte
        self.assertIn("- Algorithmique\n- Bases de données", logiciel)
        self.assertIn("Semestre | Matières", logiciel)
        self.assertIn("S1 | Maths", logiciel)
        self.assertGreater(r.score_qualite, 0.9)
        self.assertEqual(len(r.empreinte_sha256), 64)

    def test_titres_en_gras_sans_styles(self):
        def build(d):
            for titre in ("Conditions d'admission", "Frais d'inscription"):
                run = d.add_paragraph().add_run(titre)
                run.bold = True
                d.add_paragraph(LOREM)
                d.add_paragraph(LOREM)

        r = extraire_document(docx_bytes(build), "x.docx")
        self.assertEqual([s.titre for s in r.sections],
                         ["Conditions d'admission", "Frais d'inscription"])
        self.assertEqual(r.statut, Statut.OK)

    def test_document_sans_structure_est_info_pas_alerte(self):
        r = extraire_document(docx_bytes(lambda d: d.add_paragraph(LOREM)), "x.docx")
        self.assertEqual(r.statut, Statut.OK)
        self.assertEqual(r.sections[0].titre, None)
        self.assertEqual(r.sections[0].niveau, 0)
        a = next(a for a in r.avertissements if a.code == Code.STRUCTURE_ABSENTE)
        self.assertEqual(a.severite, Severite.INFO)

    def test_zone_de_texte_signalee(self):
        def build(d):
            d.add_heading("Titre", 1)
            d.add_paragraph(LOREM)
            d.element.body.insert(0, parse_xml(
                '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:r><w:txbxContent><w:p><w:r><w:t>cadre</w:t></w:r></w:p></w:txbxContent></w:r></w:p>"))

        r = extraire_document(docx_bytes(build), "x.docx")
        self.assertEqual(r.statut, Statut.PARTIEL)
        self.assertIn(Code.ELEMENTS_NON_EXTRAITS, codes(r))
        self.assertLess(r.score_qualite, 1.0)

    def test_docx_vide(self):
        r = extraire_document(docx_bytes(lambda d: None), "vide.docx")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_VIDE, codes(r))
        self.assertEqual(r.sections, [])

    def test_docx_corrompu(self):
        valide = docx_bytes(lambda d: d.add_paragraph(LOREM))
        r = extraire_document(valide[:200], "casse.docx")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_CORROMPU, codes(r))

    def test_docx_chiffre(self):
        faux = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le")
        r = extraire_document(faux, "secret.docx")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_CHIFFRE, codes(r))

    def test_ancien_doc_non_supporte(self):
        r = extraire_document(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "vieux.doc")
        self.assertIn(Code.FORMAT_NON_SUPPORTE, codes(r))


# ----------------------------------------------------------------- PDF ----
def pdf_bytes(dessiner_page, nb_pages=3, chiffre=False):
    buf = io.BytesIO()
    kw = {"encrypt": StandardEncryption("user", "owner")} if chiffre else {}
    c = canvas.Canvas(buf, pagesize=A4, **kw)
    for n in range(1, nb_pages + 1):
        dessiner_page(c, n)
        c.showPage()
    c.save()
    return buf.getvalue()


def cadre(c, n, total=3):
    c.setFont("Helvetica", 8)
    c.drawString(60, H - 30, "SmartCampus - Brochure 2026-2027")
    c.drawString(W / 2, 25, f"Page {n} / {total}")


def ligne(c, y, texte, police="Helvetica", taille=10, x=60):
    c.setFont(police, taille)
    c.drawString(x, y, texte)


@unittest.skipUnless(HAS_REPORTLAB, "reportlab requis pour générer les PDF de test")
class TestPdf(unittest.TestCase):
    def _brochure(self):
        def page(c, n):
            cadre(c, n)
            if n == 1:
                ligne(c, 760, "Cycle préparatoire", "Helvetica-Bold", 20)
                ligne(c, 720, "Conditions d'admission", "Helvetica-Bold", 14)
                ligne(c, 696, "Le candidat doit être titulaire du baccalauréat avec une")
                ligne(c, 684, "moyenne suffisante en mathématiques et en physique.")
                ligne(c, 660, "Un test de niveau est organisé avant l'inscription défini-")
                ligne(c, 648, "tive du candidat.")
            elif n == 2:
                ligne(c, 760, "Débouchés", "Helvetica-Bold", 14)
                ligne(c, 736, "•  Ingénieur logiciel")
                ligne(c, 722, "•  Chef de projet informatique")
                ligne(c, 700, "Les diplômés poursuivent en cycle ingénieur.")
            else:
                ligne(c, 760, "Frais", "Helvetica-Bold", 14)
                ligne(c, 736, "Les frais sont précisés lors de la préinscription officielle.")
        return pdf_bytes(page)

    def test_titres_pages_paragraphes_entetes(self):
        r = extraire_document(self._brochure(), "prepa.pdf")
        self.assertEqual(r.statut, Statut.OK, r.avertissements)
        self.assertEqual(r.nb_pages, 3)
        titres = [s.titre for s in r.sections]
        self.assertEqual(titres, ["Conditions d'admission", "Débouchés", "Frais"])
        # niveaux : 20 pt > 14 pt ; le titre « Cycle préparatoire » est sans texte
        # propre, il apparaît dans le chemin des sections qui suivent
        self.assertEqual(r.sections[0].chemin, ["Cycle préparatoire", "Conditions d'admission"])
        self.assertEqual(r.sections[0].niveau, 2)
        self.assertEqual(r.sections[1].chemin, ["Cycle préparatoire", "Débouchés"])
        self.assertEqual(r.sections[1].page_debut, 2)

    def test_paragraphes_recolles_et_tiret_de_coupure(self):
        r = extraire_document(self._brochure(), "prepa.pdf")
        texte = r.sections[0].texte
        self.assertIn("avec une moyenne suffisante", texte)    # 2 lignes -> 1 paragraphe
        self.assertIn("inscription définitive", texte)          # « défini-/tive » recollé
        self.assertEqual(texte.count("\n\n"), 1)                # 2 paragraphes distincts

    def test_en_tetes_pieds_et_numeros_retires(self):
        r = extraire_document(self._brochure(), "prepa.pdf")
        tout = r.en_markdown()
        self.assertNotIn("SmartCampus - Brochure", tout)
        self.assertNotIn("Page 1", tout)

    def test_puces(self):
        r = extraire_document(self._brochure(), "prepa.pdf")
        self.assertIn("- Ingénieur logiciel\n- Chef de projet informatique", r.sections[1].texte)

    def test_tableau(self):
        def page(c, n):
            ligne(c, 760, "Tarifs", "Helvetica-Bold", 18)
            ligne(c, 735, "Les frais de scolarité annuels sont indiqués dans le tableau suivant.")
            t = Table([["Parcours", "Durée", "Frais"], ["Licence", "3 ans", "3000 TND"],
                       ["Ingénieur", "5 ans", "4500 TND"]])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
            t.wrapOn(c, W, H)
            t.drawOn(c, 60, 600)
        r = extraire_document(pdf_bytes(page, 1), "tarifs.pdf")
        texte = r.texte_complet
        self.assertIn("Parcours | Durée | Frais", texte)
        self.assertIn("Licence | 3 ans | 3000 TND", texte)
        self.assertEqual(texte.count("3 ans"), 1)               # pas de doublon

    def test_page_ne_contenant_qu_un_tableau(self):
        # régression : un PDF sans aucune ligne de texte hors tableau était perdu
        def page(c, n):
            t = Table([["Parcours", "Durée"], ["Licence", "3 ans"], ["Prépa", "2 ans"]])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
            t.wrapOn(c, W, H)
            t.drawOn(c, 60, 600)
        r = extraire_document(pdf_bytes(page, 1), "seul.pdf")
        self.assertIn("Licence | 3 ans", r.texte_complet)
        self.assertNotEqual(r.statut, Statut.ECHEC)

    def test_quadrillage_pleine_page_n_est_pas_un_tableau(self):
        # régression : un diagramme à nombreuses lignes avalait tout le texte
        def page(c, n):
            c.setLineWidth(0.5)
            for i in range(0, 12):
                c.line(30, 60 + i * 60, W - 30, 60 + i * 60)
                c.line(30 + i * 45, 60, 30 + i * 45, H - 60)
            ligne(c, 400, "Texte du schéma visible malgré le quadrillage de la page")
        r = extraire_document(pdf_bytes(page, 1), "schema.pdf")
        self.assertIn("Texte du schéma visible", r.texte_complet)

    def test_scan_sans_texte(self):
        img = Image.effect_noise((600, 800), 60).convert("RGB")
        def page(c, n):
            c.drawImage(ImageReader(img), 0, 0, width=W, height=H)
        r = extraire_document(pdf_bytes(page, 2), "scan.pdf", SANS_OCR)
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.SCAN_SANS_TEXTE, codes(r))
        self.assertEqual(r.avertissements[0].pages, [1, 2])
        self.assertEqual(r.score_qualite, 0.0)

    def test_pages_scannees_partielles(self):
        img = Image.effect_noise((600, 800), 60).convert("RGB")
        def page(c, n):
            if n < 3:
                ligne(c, 760, f"Section {n}", "Helvetica-Bold", 16)
                ligne(c, 730, LOREM[:90])
                ligne(c, 718, LOREM[90:])
            else:
                c.drawImage(ImageReader(img), 0, 0, width=W, height=H)
        r = extraire_document(pdf_bytes(page, 3), "mixte.pdf",SANS_OCR)
        self.assertEqual(r.statut, Statut.PARTIEL)
        a = next(a for a in r.avertissements if a.code == Code.PAGES_SANS_TEXTE)
        self.assertEqual(a.pages, [3])
        self.assertTrue(r.est_exploitable)
        self.assertLess(r.score_qualite, 0.7)

    def test_pdf_corrompu(self):
        r = extraire_document(b"%PDF-1.4\nce n'est pas un vrai pdf\n%%EOF", "casse.pdf")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_CORROMPU, codes(r))

    def test_pdf_chiffre(self):
        r = extraire_document(pdf_bytes(lambda c, n: ligne(c, 700, LOREM), 1, chiffre=True), "secret.pdf")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_CHIFFRE, codes(r))

    def test_pdf_sans_page_vide(self):
        r = extraire_document(pdf_bytes(lambda c, n: None, 1), "blanc.pdf")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_VIDE, codes(r))

    def test_pdf_tronque_si_trop_de_pages(self):
        def page(c, n):
            ligne(c, 700, LOREM[:90])
            ligne(c, 688, LOREM[90:])
        r = extraire_document(pdf_bytes(page, 5), "long.pdf", ConfigExtraction(pages_max=2))
        self.assertEqual(r.statut, Statut.PARTIEL)
        self.assertIn(Code.EXTRACTION_TRONQUEE, codes(r))
        self.assertEqual(r.nb_pages, 5)

    @unittest.skipUnless(Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists(), "police absente")
    def test_pdf_arabe_signale_en_info(self):
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        pdfmetrics.registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
        def page(c, n):
            ligne(c, 700, "المعهد الدولي للتكنولوجيا بصفاقس", "DejaVu", 14)
            ligne(c, 680, "Institut International de Technologie de Sfax", "DejaVu", 14)
        r = extraire_document(pdf_bytes(page, 1), "ar.pdf")
        self.assertIn(r.statut, (Statut.OK, Statut.PARTIEL))
        self.assertGreater(r.metadonnees["scripts"]["arabe"], 0.3)
        a = next(a for a in r.avertissements if a.code == Code.ARABE_A_VERIFIER)
        self.assertEqual(a.severite, Severite.INFO)


# ------------------------------------------------------------- service ----
class TestService(unittest.TestCase):
    def test_format_non_supporte(self):
        r = extraire_document(b"juste du texte", "notes.rtf")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FORMAT_NON_SUPPORTE, codes(r))

    def test_fichier_vide(self):
        r = extraire_document(b"", "vide.pdf")
        self.assertIn(Code.FICHIER_VIDE, codes(r))

    def test_trop_volumineux(self):
        r = extraire_document(b"%PDF-" + b"0" * 2000, "gros.pdf", ConfigExtraction(taille_max_octets=1000))
        self.assertIn(Code.FICHIER_TROP_VOLUMINEUX, codes(r))

    def test_chemin_ou_octets_donnent_le_meme_resultat(self):
        contenu = docx_bytes(lambda d: (d.add_heading("Titre", 1), d.add_paragraph(LOREM)))
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "a.docx"
            chemin.write_bytes(contenu)
            r1 = extraire_document(chemin)
            r2 = extraire_document(os.fspath(chemin))
        r3 = extraire_document(contenu, "a.docx")
        self.assertEqual(r1.empreinte_sha256, r3.empreinte_sha256)
        self.assertEqual(r1.nom_fichier, "a.docx")
        self.assertEqual(r1.sections, r2.sections)
        self.assertEqual(r1.sections, r3.sections)

    def test_format_detecte_par_le_contenu_pas_par_l_extension(self):
        contenu = docx_bytes(lambda d: (d.add_heading("Titre", 1), d.add_paragraph(LOREM)))
        r = extraire_document(contenu, "mal_nomme.pdf")
        self.assertEqual(r.format, "docx")
        self.assertEqual(r.statut, Statut.OK)

    def test_fichier_introuvable_leve_une_erreur_d_acces(self):
        with self.assertRaises(FileNotFoundError):
            extraire_document("/chemin/qui/n/existe/pas.pdf")

    def test_to_dict_serialisable_json(self):
        import json
        r = extraire_document(docx_bytes(lambda d: (d.add_heading("T", 1), d.add_paragraph(LOREM))), "a.docx")
        data = json.loads(json.dumps(r.to_dict()))
        self.assertEqual(data["statut"], "ok")
        self.assertEqual(data["sections"][0]["chemin"], ["T"])
def page_image(lignes_par_bloc, titre="Admission", taille=44, pas=56):
    """PDF d'une page A4 = une image contenant du texte (simule un scan).
    `lignes_par_bloc` : liste de (x, [lignes]) ; une ligne vide = saut de paragraphe."""
    from PIL import ImageDraw, ImageFont
    img = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(img)
    if titre:
        d.text((150, 200), titre, font=ImageFont.load_default(size=110), fill="black")
    corps = ImageFont.load_default(size=taille)
    for x, lignes in lignes_par_bloc:
        y = 420
        for ligne_ in lignes:
            if ligne_:
                d.text((x, y), ligne_, font=corps, fill="black")
                y += pas
            else:
                y += 90
    return pdf_bytes(lambda c, n: c.drawImage(ImageReader(img), 0, 0, width=W, height=H), 1)


@unittest.skipUnless(HAS_OCR, "reportlab + Tesseract (langue eng) requis")
class TestOcr(unittest.TestCase):
    CFG = ConfigExtraction(ocr_langues="eng")

    def test_page_image_lue_par_ocr_avec_titre(self):
        data = page_image([(150, [
            "Students must hold a high school diploma",
            "with good results in mathematics and physics.", "",
            "Engineering programs last five years",
            "and prepare for software careers."])])
        r = extraire_document(data, "scan.pdf", self.CFG)
        self.assertIn(r.statut, (Statut.OK, Statut.PARTIEL))
        self.assertTrue(r.est_exploitable)
        self.assertEqual(r.sections[0].titre, "Admission")
        texte = r.texte_complet.lower()
        self.assertIn("high school diploma", texte)
        self.assertIn("software careers", texte)
        self.assertEqual(texte.count("\n\n"), 1)            # 2 paragraphes, lignes recollées
        a = next(a for a in r.avertissements if a.code == Code.OCR_UTILISE)
        self.assertEqual((a.severite, a.pages), (Severite.INFO, [1]))
        self.assertGreater(r.metadonnees["ocr"]["confiance_moyenne"], 70)
        self.assertLess(r.score_qualite, 1.0)                 # texte OCR : jamais 1.0
        self.assertNotIn(Code.SCAN_SANS_TEXTE, codes(r))

    def test_deux_colonnes_dans_l_ordre_de_lecture(self):
        data = page_image([
            (150, [f"Left column {n} line here" for n in ("first", "second", "third", "fourth", "fifth", "sixth")]),
            (1000, [f"Right column {n} line here" for n in ("first", "second", "third", "fourth", "fifth", "sixth")]),
        ])
        texte = extraire_document(data, "col.pdf", self.CFG).texte_complet.lower()
        self.assertLess(texte.index("left column sixth"), texte.index("right column first"))

    def test_langue_demandee_non_installee(self):
        data = page_image([(150, ["Students must hold a high school diploma"])])
        r = extraire_document(data, "scan.pdf", ConfigExtraction(ocr_langues="zzz+eng"))
        self.assertIn(Code.OCR_LANGUE_MANQUANTE, codes(r))
        self.assertIn("high school", r.texte_complet.lower())    # repli sur eng
        self.assertEqual(r.statut, Statut.PARTIEL)


@unittest.skipUnless(HAS_REPORTLAB, "reportlab requis")
class TestOcrIndisponible(unittest.TestCase):
    def test_tesseract_absent_scan_signale(self):
        data = page_image([(150, ["Students must hold a high school diploma"])])
        with mock.patch.object(ocr_mod, "trouver_tesseract", return_value=None):
            r = extraire_document(data, "scan.pdf")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.OCR_INDISPONIBLE, codes(r))
        self.assertIn(Code.SCAN_SANS_TEXTE, codes(r))

    def test_ocr_desactive(self):
        data = page_image([(150, ["Students must hold a high school diploma"])])
        r = extraire_document(data, "scan.pdf", SANS_OCR)
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertNotIn(Code.OCR_INDISPONIBLE, codes(r))

    def test_pdf_avec_texte_n_appelle_jamais_tesseract(self):
        with mock.patch.object(ocr_mod, "trouver_tesseract", side_effect=AssertionError("appelé")):
            r = extraire_document(pdf_bytes(lambda c, n: ligne(c, 700, LOREM), 1), "texte.pdf")
        self.assertNotIn(Code.OCR_UTILISE, codes(r))


class TestOcrOutils(unittest.TestCase):
    def test_choix_des_langues(self):
        dispo = frozenset({"eng", "fra", "osd"})
        self.assertEqual(ocr_mod.choisir_langues("fra+eng", dispo), ("fra+eng", []))
        self.assertEqual(ocr_mod.choisir_langues("fra+ara", dispo), ("fra", ["ara"]))
        self.assertEqual(ocr_mod.choisir_langues("ara", dispo), ("eng", ["ara"]))
        self.assertEqual(ocr_mod.choisir_langues("ara", frozenset({"osd"})), ("", ["ara"]))

    def test_lecture_tsv(self):
        tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
               "5\t1\t1\t1\t1\t1\t100\t200\t300\t40\t95.5\tBonjour\n"
               "5\t1\t1\t1\t1\t2\t420\t200\t300\t40\t92.0\tIIT\n"
               "5\t1\t1\t1\t1\t3\t760\t200\t100\t40\t10.0\tbruit\n"      # confiance trop basse
               "5\t1\t2\t1\t1\t1\t100\t600\t300\t40\t90.0\tSfax\n")
        res = ocr_mod._lire_tsv(tsv, ConfigExtraction())
        self.assertEqual([l.texte for l in res.lignes], ["Bonjour IIT", "Sfax"])
        self.assertEqual([l.debut_paragraphe for l in res.lignes], [True, True])
        self.assertAlmostEqual(res.lignes[0].top, 200 * 72 / ConfigExtraction().ocr_dpi)  
class TestTxt(unittest.TestCase):
    TEXTE = (
        "# Licences\n\n"
        "Les licences durent trois ans.\n"
        "Elles préparent à l'insertion professionnelle.\n\n"
        "1. Conditions d'accès\n\n"
        "Baccalauréat requis avec une bonne moyenne en mathématiques.\n\n"
        "Pièces à fournir\n================\n\n"
        "- Copie du baccalauréat\n- Pièce d'identité\n\n"
        "DÉBOUCHÉS\n\n"
        "Développeur, analyste, chef de projet informatique.\n"
    )

    def test_titres_paragraphes_listes(self):
        r = extraire_document(self.TEXTE.encode("utf-8"), "licences.txt")
        self.assertEqual(r.format, "txt")
        self.assertEqual(r.statut, Statut.OK)
        self.assertEqual(
            [(s.niveau, s.titre) for s in r.sections],
            [(1, "Licences"), (1, "1. Conditions d'accès"),
             (1, "Pièces à fournir"), (1, "DÉBOUCHÉS")],
        )
        self.assertIn("trois ans. Elles préparent", r.sections[0].texte)
        self.assertIn("- Copie du baccalauréat\n- Pièce d'identité", r.sections[2].texte)

    def test_liste_numerotee_n_est_pas_un_titre(self):
        r = extraire_document(
            "Matières :\n\n1. Maths\n2. Physique\n3. Informatique\n".encode(), "x.txt")
        self.assertEqual(r.sections[0].titre, None)
        self.assertIn("1. Maths\n2. Physique", r.sections[0].texte)

    def test_encodage_windows_1252(self):
        r = extraire_document("Frais d'inscription : 3000 € — été\n".encode("cp1252"), "x.txt")
        self.assertEqual(r.metadonnees["encodage"], "cp1252")
        self.assertIn("3000 € — été", r.texte_complet)

    def test_utf8_avec_bom_et_retours_windows(self):
        r = extraire_document(b"\xef\xbb\xbfBonjour les candidats\r\nBienvenue a l'IIT de Sfax.\r\n", "x.txt")
        self.assertTrue(r.texte_complet.startswith("Bonjour"))
        self.assertNotIn("\r", r.texte_complet)

    def test_txt_vide(self):
        r = extraire_document(b"  \n\n  \n", "vide.txt")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_VIDE, codes(r))

    def test_fichier_binaire_renomme_en_txt(self):
        r = extraire_document(b"\x00\x01\x02" * 100, "faux.txt")
        self.assertEqual(r.statut, Statut.ECHEC)
        self.assertIn(Code.FICHIER_CORROMPU, codes(r))


class TestTextUtils(unittest.TestCase):
    def test_nettoyer(self):
        self.assertEqual(nettoyer_texte("ﬁnan(cid:12)ce\u00ad  x\ufffd"), "finance x")
        self.assertEqual(nettoyer_texte("ﻣﺮﺣﺒﺎ"), "مرحبا")

    def test_ratio_illisible(self):
        self.assertGreater(ratio_illisible("(cid:1)(cid:2)(cid:3) ab"), 0.5)
        self.assertEqual(ratio_illisible("texte normal"), 0.0)

    def test_puces_et_titres(self):
        self.assertEqual(detecter_puce("•  Maths"), (True, "- Maths"))
        self.assertEqual(detecter_puce("2) Physique"), (True, "2) Physique"))
        self.assertEqual(detecter_puce("Texte"), (False, "Texte"))
        self.assertTrue(est_titre_plausible("1. Conditions d'accès"))
        self.assertFalse(est_titre_plausible("Ceci est une phrase complète."))

    def test_joindre_lignes(self):
        self.assertEqual(joindre_lignes("informa-", "tion"), "information")
        self.assertEqual(joindre_lignes("avec une", "moyenne"), "avec une moyenne")

    def test_scripts(self):
        s = proportion_scripts("abc مرحبا")
        self.assertAlmostEqual(s["arabe"] + s["latin"], 1.0, places=2)

# =========================================================================
# Corrections SA-44 : arabe, colonnes, lignes oubliées, titres perdus, lien SA-41/42
# Ces tests ne sont PAS sautés : si Tesseract, l'arabe ou la police manquent
# dans l'image Docker, ils échouent avec un message qui dit quoi installer.
# =========================================================================
# POLICE_DEJAVU = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
POLICE_DEJAVU = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

if not POLICE_DEJAVU.exists():
    POLICE_DEJAVU = Path("C:/Windows/Fonts/arial.ttf")
PHRASES_AR = [
    "المعهد الدولي للتكنولوجيا يقدم الإجازة في الإعلامية",
    "رسوم التسجيل خمسة آلاف وثمانمائة دينار",
    "شروط القبول معدل عام لا يقل عن اثني عشر",
]


def _verifier_installation_ocr():
    from PIL import features
    cmd = ocr_mod.trouver_tesseract()
    assert cmd, "Tesseract absent : il doit être installé dans backend/Dockerfile"
    manquantes = {"fra", "eng", "ara"} - ocr_mod.langues_installees(cmd)
    assert not manquantes, f"Langues Tesseract manquantes : {manquantes} (Dockerfile)"
    assert POLICE_DEJAVU.exists(), "Police DejaVu absente : ajouter fonts-dejavu-core (Dockerfile)"
    assert features.check("raqm"), "Écriture arabe indisponible : ajouter libfribidi0 (Dockerfile)"
    return cmd


def _image_texte(lignes, largeur=2480, hauteur=3508, taille=48):          # page A4 entière, 300 dpi
    """Image en niveaux de gris. lignes : (x, y, texte, arabe) ; pour l'arabe, x = bord droit."""
    from PIL import ImageDraw, ImageFont
    img = Image.new("L", (largeur, hauteur), 255)
    d = ImageDraw.Draw(img)
    for x, y, texte, arabe, *autre_taille in lignes:
        t = autre_taille[0] if autre_taille else taille
        if arabe:
            police = ImageFont.truetype(str(POLICE_DEJAVU), t, layout_engine=ImageFont.Layout.RAQM)
            x -= d.textlength(texte, font=police, direction="rtl")
            d.text((x, y), texte, font=police, fill=0, direction="rtl", language="ar")
        else:
            d.text((x, y), texte, font=ImageFont.truetype(str(POLICE_DEJAVU), t), fill=0)
    return img


def _pdf_image(img, texte_cache=None):
    """PDF A4 contenant l'image (proportions gardées) et, en option, un texte invisible."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    hauteur = W * img.height / img.width
    def dessiner(c, n):
        c.drawImage(ImageReader(img.convert("RGB")), 0, H - hauteur, width=W, height=hauteur)
        if texte_cache:
            if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("DejaVu", str(POLICE_DEJAVU)))
            t = c.beginText(40, H - 60)
            t.setTextRenderMode(3)                       # texte invisible
            t.setFont("DejaVu", 12)
            t.textLine(texte_cache)
            c.drawText(t)
    return pdf_bytes(dessiner, 1)


class TestCorrectionsSA44(unittest.TestCase):

    # ---- script : il imposait "fra+eng" et écrasait la config (arabe illisible)
    def test_script_garde_les_langues_de_la_config(self):
        from scripts import extraire_document as script
        vues = []
        def faux_extraire(chemin, config=None, **kw):
            vues.append(config.ocr_langues)
            return extraire_document(b"Bonjour tout le monde, texte de test.", "a.txt")
        with tempfile.TemporaryDirectory() as dossier:
            Path(dossier, "note.txt").write_text("Bonjour", encoding="utf-8")
            with mock.patch.object(script, "extraire_document", side_effect=faux_extraire):
                script.main([dossier])                   # les .txt sont aussi lus
        self.assertEqual(vues, [ConfigExtraction().ocr_langues])
        self.assertIn("ara", vues[0])

    # ---- sections : un titre suivi d'un autre titre (ou en fin) était perdu
    def test_titre_sans_texte_n_est_pas_perdu(self):
        from app.services.extraction.sections import ConstructeurSections
        c = ConstructeurSections()
        c.ajouter_titre("Licences", 1)
        c.ajouter_titre("Génie logiciel", 2)            # sous-titre : « Licences » reste dans le chemin
        c.ajouter_texte("Programme de la licence.")
        c.ajouter_titre("Frais : 5800 TND", 1)          # titre suivi d'un titre de même niveau
        c.ajouter_titre("Contact : admission@iit.tn", 1)  # dernier titre, sans texte
        sections = c.terminer()
        tout = " ".join(s.texte for s in sections)
        self.assertIn("Frais : 5800 TND", tout)
        self.assertIn("admission@iit.tn", tout)
        self.assertNotIn("Licences", tout)               # pas de doublon : il est dans le chemin
        self.assertEqual(sections[0].chemin, ["Licences", "Génie logiciel"])

    # ---- lisibilité : police arabe à codage maison, sans « (cid:n) »
    def test_police_mal_codee_jugee_illisible(self):
        self.assertGreater(ratio_illisible("um¿m Ý‹ƒm Øó × ¹£m Š Ø~Ø¿m ¥×Êm Íûƒ¿m ÑÌƒ¿m"), 0.05)
        self.assertEqual(ratio_illisible("Frais : 5800 TND pour l’année « préparatoire », cœur, 20 °C."), 0)
        self.assertEqual(ratio_illisible(PHRASES_AR[0]), 0)

    def test_police_mal_codee_lue_par_ocr(self):
        _verifier_installation_ocr()
        img = _image_texte([(2280, 150, PHRASES_AR[0], True), (2280, 270, PHRASES_AR[2], True)],
                           hauteur=500, taille=56)
        r = extraire_document(_pdf_image(img, "um¿m Ý‹ƒm Øó × ¹£m Š Ø~Ø¿m ¥×Êm Íûƒ¿m ÑÌƒ¿m"), "ar.pdf")
        self.assertIn(Code.OCR_UTILISE, codes(r))
        self.assertIn(PHRASES_AR[0], r.en_markdown())
        self.assertNotIn("Ø", r.en_markdown())

    # ---- arabe d'un PDF texte : lettres et mots remis dans le sens de lecture
    def test_ligne_arabe_pdf_remise_a_l_endroit(self):
        from app.services.extraction.colonnes import texte_ligne_pdf
        def car(texte, x):
            return {"text": texte, "x0": x, "x1": x + 8, "top": 0, "size": 10}
        # « رسوم 5800 فلا » stocké de gauche à droite : فلا | 5800 | رسوم, lettres à l'envers ;
        # « لا » est UN glyphe (ligature), présent deux fois au même endroit
        chars = [car("لا", 0), car("لا", 0), car("ف", 8),
                 car(" ", 16), *[car(ch, 20 + 8 * i) for i, ch in enumerate("5800")],
                 car(" ", 52), *[car(ch, 56 + 8 * i) for i, ch in enumerate("موسر")]]
        self.assertEqual(texte_ligne_pdf(chars), "رسوم 5800 فلا")
        self.assertIsNone(texte_ligne_pdf([car("A", 0), car("b", 8)]))   # latin : inchangé

    def test_pdf_texte_arabe_lu_dans_le_bon_sens(self):
        # un vrai PDF arabe (Word, navigateur...) range les lettres de gauche à droite :
        # on dessine la ligne telle qu'elle est stockée, mots et lettres à l'envers
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("DejaVu", str(POLICE_DEJAVU)))
        logique = "رسوم التسجيل 5800 دينار"
        visuel = " ".join(m if m.isdigit() else m[::-1] for m in reversed(logique.split()))
        def page(c, n):
            ligne(c, 700, visuel, "DejaVu", 14, x=300)
            ligne(c, 680, "Frais : 5800 TND par an pour le cycle préparatoire.", "DejaVu", 14)
        texte = extraire_document(pdf_bytes(page, 1), "ar.pdf", SANS_OCR).en_markdown()
        self.assertIn(logique, texte)
        self.assertIn("Frais : 5800 TND par an", texte)                   # le français reste intact

    # ---- colonnes d'un PDF texte
    def test_pdf_texte_deux_colonnes(self):
        def page(c, n):
            ligne(c, 780, "Brochure Licence en Informatique – IIT – présentation générale")
            for i in range(1, 11):
                ligne(c, 750 - i * 16, f"Gauche {i} : programme du semestre {i}.")
                ligne(c, 750 - i * 16, f"Droite {i} : frais 5800 TND, réduction {i} %.", x=320)
            ligne(c, 520, "Pied de texte sur toute la largeur : admission@iit.tn, 71 000 000.")
        texte = extraire_document(pdf_bytes(page, 1), "col.pdf", SANS_OCR).en_markdown()
        self.assertLess(texte.index("Gauche 10"), texte.index("Droite 1 "))
        self.assertLess(texte.index("Droite 10"), texte.index("Pied de texte"))

    def test_tableau_sans_traits_garde_les_montants_sur_leur_ligne(self):
        lignes_frais = [("Frais d'inscription", "300 TND"), ("Cycle préparatoire", "5800 TND"),
                        ("Licence informatique", "4800 TND"), ("Cycle ingénieur", "6900 TND"),
                        ("Mastère marketing", "7200 TND"), ("Assurance", "50 TND"),
                        ("Carte étudiant", "20 TND"), ("Total minimum", "350 TND")]
        def page(c, n):
            ligne(c, 780, "Tableau des frais 2026-2027")
            for i, (libelle, montant) in enumerate(lignes_frais):
                ligne(c, 750 - i * 20, libelle)
                ligne(c, 750 - i * 20, montant, x=420)
        texte = extraire_document(pdf_bytes(page, 1), "frais.pdf", SANS_OCR).en_markdown()
        self.assertIn("Cycle préparatoire 5800 TND", texte)

    # ---- OCR : colonnes alignées, arabe, ligne oubliée
    def test_scan_deux_colonnes_alignees(self):
        # mise en page où Tesseract seul séparait « Gauche 1 : » de « le semestre 1 couvre »
        _verifier_installation_ocr()
        lignes = [(200, 200, "Brochure scannée Marketing digital", False, 60)]
        for i in range(1, 11):
            lignes += [(200, 400 + i * 70, f"Gauche {i} : le semestre {i} couvre", False),
                       (1330, 400 + i * 70, f"Droite {i} : frais 5800 TND par an", False)]
        texte = extraire_document(_pdf_image(_image_texte(lignes, taille=40)), "scan.pdf").en_markdown()
        for i in (1, 5, 10):
            self.assertRegex(texte, rf"Gauche {i} ?: le semestre {i} couvre")   # l'OCR peut coller « 1: »
        self.assertLess(texte.index("semestre 10 couvre"), texte.index("Droite 1"))

    def test_arabe_avant_l_anglais_dans_les_langues(self):
        # avec "fra+eng+ara", Tesseract lisait des mots arabes en lettres latines
        langues = ConfigExtraction().ocr_langues.split("+")
        self.assertLess(langues.index("ara"), langues.index("eng"))

    def test_scan_arabe_lu_en_arabe(self):
        _verifier_installation_ocr()
        img = _image_texte([(2280, 200 + i * 120, p, True) for i, p in enumerate(PHRASES_AR)], taille=56)
        texte = extraire_document(_pdf_image(img), "ar.pdf").en_markdown()
        self.assertGreater(proportion_scripts(texte)["arabe"], 0.95)   # pas de lettres latines inventées
        for phrase in PHRASES_AR:
            self.assertIn(phrase, texte)

    def test_filet_retrouve_une_ligne_oubliee(self):
        cmd = _verifier_installation_ocr()
        img = _image_texte([(2280, 200 + i * 120, p, True) for i, p in enumerate(PHRASES_AR)],
                           hauteur=700, taille=56)
        cfg = ConfigExtraction()
        mots, _ = ocr_mod._mots_tsv(ocr_mod._tesseract(img.convert("RGB"), cmd, cfg.ocr_langues, cfg, 3), cfg)
        sans_la_2e = [m for m in mots if not 300 <= m["top"] <= 360]      # on « oublie » la 2e ligne
        zones = ocr_mod.zones_oubliees(img, sans_la_2e)
        self.assertTrue(any(y0 <= 345 and y1 >= 330 for _, y0, _, y1 in zones))

        # selon sa version, Tesseract oublie la ligne du prix (A), la lit avec une
        # confiance très faible (B), ou doute d'un seul mot (C) : tout doit revenir à sa place.
        # Tesseract 5.5 ne rend en plus RIEN en psm 7 sur cette ligne (psm7_muet) :
        # le filet doit alors relire en psm 13.
                # sans aucune simulation : Tesseract 5.5 oublie déjà lui-même la ligne du prix
        reel = ocr_mod.ocr_image(img, cmd, cfg.ocr_langues, cfg)
        self.assertEqual([l.texte for l in reel.lignes], PHRASES_AR)
        deja_oubliee = reel.lignes_recuperees              # 0 (Tesseract 5.3) ou 1 (Tesseract 5.5)
        
        vrai_tesseract = ocr_mod._tesseract
        def tesseract_defaillant(cas, psm7_muet):
            def faux(image, commande, langues, config, psm):
                sortie = vrai_tesseract(image, commande, langues, config, psm)
                if psm == 7 and psm7_muet:
                    return sortie.splitlines()[0]        # en-tête TSV seul : aucun mot
                if psm != 3:
                    return sortie                        # la relecture du filet reste réelle
                lignes = sortie.split("\n")
                resultat = [lignes[0]]
                for ligne_tsv in lignes[1:]:
                    c = ligne_tsv.split("\t")
                    if len(c) >= 12 and c[0] == "5" and cas == "C" and c[11].strip() == "للتكنولوجيا":
                        c[10] = "20.0"                    # un seul mot douteux dans la 1re ligne
                        ligne_tsv = "\t".join(c)
                    elif len(c) >= 12 and c[0] == "5" and cas != "C" and 300 <= int(c[7]) <= 360:
                        if cas == "A":
                            continue                      # 2e ligne oubliée
                        c[10] = "20.0"                    # 2e ligne très peu sûre
                        ligne_tsv = "\t".join(c)
                    resultat.append(ligne_tsv)
                return "\n".join(resultat)
            return faux
        for cas in ("A", "B", "C"):
            for psm7_muet in (False, True):
                with mock.patch.object(ocr_mod, "_tesseract", side_effect=tesseract_defaillant(cas, psm7_muet)):
                    r = ocr_mod.ocr_image(img, cmd, cfg.ocr_langues, cfg)
                message = f"cas {cas}, psm 7 muet : {psm7_muet}"
                self.assertEqual([l.texte for l in r.lignes], PHRASES_AR, message)   # complet, dans l'ordre
                # cas C : le mot douteux + la ligne du prix si cette version l'oublie déjà
                attendu = 1 + deja_oubliee if cas == "C" else 1
                self.assertEqual(r.lignes_recuperees, attendu, message)   
            
            

# ---- lien avec SA-41 / SA-42 (base de données : fixtures pytest)
def test_extraire_une_version_importee(db_session, tmp_path, monkeypatch):
    from fastapi import UploadFile
    from sqlalchemy import select

    from app.core.config import settings
    from app.models.catalogue import Etablissement
    from app.models.utilisateur import Utilisateur
    from app.services import document_service
    from app.services.extraction import extraire_version

    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))
    iit = db_session.scalar(select(Etablissement).where(Etablissement.code == "IIT"))
    responsable = Utilisateur(email="sa44@example.com", mot_de_passe_hash="x", role="responsable",
                              nom="Test", prenom="SA44", etablissement_id=iit.id)
    db_session.add(responsable)
    db_session.flush()
    contenu = pdf_bytes(lambda c, n: ligne(c, 700, "Cycle préparatoire : 5800 TND par an. " + LOREM), 1)
    document = document_service.creer_document(
        db_session, responsable, UploadFile(file=io.BytesIO(contenu), filename="brochure.pdf"),
        "Brochure", "brochure")
    version = document_service.version_courante(db_session, document)

    r = extraire_version(version)
    assert r.est_exploitable and r.nom_fichier == "brochure.pdf"
    assert "5800 TND" in r.texte_complet
    assert r.empreinte_sha256 == version.empreinte

    version.empreinte = "0" * 64                          # fichier modifié depuis l'import
    assert Code.EMPREINTE_DIFFERENTE in codes(extraire_version(version))
    version.url_fichier = "999/absent.pdf"
    assert codes(extraire_version(version)) == [Code.FICHIER_INTROUVABLE]
    
    
if __name__ == "__main__":
    unittest.main()
