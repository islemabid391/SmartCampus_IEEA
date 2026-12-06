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
        self.assertAlmostEqual(res.lignes[0].top, 200 * 72 / 200)  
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


if __name__ == "__main__":
    unittest.main()
