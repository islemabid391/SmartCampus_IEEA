"""Extraction PDF (pdfplumber / pdfminer.six, licence MIT).

Principe :
  1. lecture ligne par ligne avec taille et graisse de police ;
  2. retrait des en-têtes / pieds de page répétés et des numéros de page ;
  3. titres = lignes nettement plus grandes que le corps du texte, ou lignes
     courtes entièrement en gras ; niveaux déduits des tailles ;
  4. tableaux ruling-lines réécrits en lignes « a | b | c » ;
  5. pages images lues par OCR (Tesseract) si disponible, sinon signalées.
"""
from __future__ import annotations

import io
import logging
import math
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from app.services.extraction import ocr
from app.services.extraction.colonnes import texte_ligne_pdf, zones_de_lecture
from app.services.extraction.models import (
    Avertissement, CodeAvertissement, ConfigExtraction, ExtractionBrute,
    ExtractionImpossible, Severite,
)
from app.services.extraction.sections import ConstructeurSections
from app.services.extraction.text_utils import (
    detecter_puce, est_numero_de_page, est_titre_plausible, nettoyer_texte,
    niveaux_par_style, ratio_illisible, taille_dominante,
)

log = logging.getLogger(__name__)

_RE_GRAS = re.compile(r"bold|black|heavy|demi|semibold|-bd\b|,bd\b", re.I)
_ZONE_HAUT, _ZONE_BAS = 0.07, 0.93


@dataclass
class _Item:
    page: int
    genre: str            # "ligne" | "table"
    texte: str
    top: float
    bottom: float
    taille: float = 0.0
    gras: bool = False
    puce: bool = False
    zone: bool = False    # dans la marge haute ou basse (en-tête / pied de page)
    debut_paragraphe: bool = False   # OCR : première ligne d'un nouveau bloc
    ocr: bool = False                # ligne issue de l'OCR (hauteurs de ligne instables)
    ref: float = 0.0                 # OCR : hauteur de ligne médiane de la page
    ordre: int = 0                   # zone de lecture (colonnes) : lue avant les suivantes

@dataclass
class _Page:
    num: int
    items: list[_Item]
    nb_caracteres: int
    couverture_images: float
    texte_brut: str
    graphique: bool = False   # page sans texte mais avec du dessin vectoriel


class _EtatOcr:
    """Initialisé à la première page image rencontrée (OCR « paresseux »)."""

    def __init__(self) -> None:
        self.initialise = False
        self.commande: str | None = None
        self.langues = ""
        self.nb_pages = 0

    @property
    def pret(self) -> bool:
        return bool(self.commande and self.langues)

    def initialiser(self, config: ConfigExtraction, brut: ExtractionBrute) -> None:
        self.initialise = True
        self.commande = ocr.trouver_tesseract()
        if not self.commande:
            brut.avertissements.append(Avertissement(
                CodeAvertissement.OCR_INDISPONIBLE,
                "Des pages sont des images mais Tesseract (OCR) n'est pas installé : "
                "installez-le ou définissez la variable TESSERACT_CMD.",
                Severite.ALERTE,
            ))
            return
        installees = ocr.langues_installees(self.commande)
        self.langues, manquantes = ocr.choisir_langues(config.ocr_langues, installees)
        brut.ocr_langues = self.langues
        if manquantes or not self.langues:
            brut.avertissements.append(Avertissement(
                CodeAvertissement.OCR_LANGUE_MANQUANTE,
                f"Langue(s) OCR non installée(s) : {', '.join(manquantes)}. "
                + (f"Utilisation de : {self.langues}." if self.langues else "OCR impossible."),
                Severite.ALERTE,
            ))




def _page_image(analyse: "_Page", config: ConfigExtraction) -> bool:
    peu_de_texte = (
        analyse.nb_caracteres < config.seuil_page_sans_texte
    )

    texte_illisible = (
        bool(analyse.texte_brut.strip())
        and ratio_illisible(analyse.texte_brut) > config.seuil_illisible_page
    )

    image_ou_graphique = (
        analyse.couverture_images >= config.couverture_image_min
        or analyse.graphique
    )

    return (peu_de_texte and image_ou_graphique) or texte_illisible

def _lire_par_ocr(page, analyse: "_Page", brut: ExtractionBrute, etat: _EtatOcr,
                  config: ConfigExtraction) -> None:
    if not etat.initialise:
        etat.initialiser(config, brut)
    if not etat.pret or etat.nb_pages >= config.ocr_pages_max:
        return
    try:
        image = page.to_image(resolution=config.ocr_dpi).original
        resultat = ocr.ocr_image(image, etat.commande, etat.langues, config)
    except Exception:
        log.warning("OCR impossible pour la page %s", analyse.num, exc_info=True)
        return
    etat.nb_pages += 1
    if resultat.nb_caracteres < config.seuil_page_sans_texte:
        return                     # rien de lisible : la page reste signalée
    hauteur = float(page.height)
    if not resultat.lignes:
        return

    mediane = statistics.median(l.taille for l in resultat.lignes)
    
    analyse.items = [
        _Item(
            page=analyse.num, genre="ligne", texte=l.texte, top=l.top, bottom=l.bottom,
            taille=float(round(l.taille)), debut_paragraphe=l.debut_paragraphe, ocr=True, ref=mediane,
            zone=l.top < _ZONE_HAUT * hauteur or l.bottom > _ZONE_BAS * hauteur,
        )
        for l in resultat.lignes
    ]
    analyse.nb_caracteres = resultat.nb_caracteres
    analyse.texte_brut = "\n".join(ligne.texte for ligne in resultat.lignes)
    brut.pages_ocr.append(analyse.num)
    brut.ocr_confiances.append(resultat.confiance_moyenne)
    if resultat.lignes_recuperees:
        brut.pages_lignes_recuperees.append(analyse.num)

def extraire_pdf(contenu: bytes, config: ConfigExtraction) -> ExtractionBrute:
    try:
        pdf = pdfplumber.open(io.BytesIO(contenu))
    except Exception as exc:
        # pdfplumber encapsule les erreurs de pdfminer dans PdfminerException
        origine = exc.args[0] if exc.args and isinstance(exc.args[0], BaseException) else exc
        if isinstance(origine, PDFPasswordIncorrect):
            raise ExtractionImpossible(
                CodeAvertissement.FICHIER_CHIFFRE,
                "Le PDF est protégé par mot de passe : impossible de le lire.",
            ) from exc
        raise ExtractionImpossible(
            CodeAvertissement.FICHIER_CORROMPU,
            "Le fichier PDF est corrompu ou illisible.",
        ) from exc

    brut = ExtractionBrute()
    with pdf:
        total = len(pdf.pages)
        brut.nb_pages = total
        pages_a_lire = pdf.pages[: config.pages_max]
        brut.nb_pages_analysees = len(pages_a_lire)
        if total > config.pages_max:
            brut.tronque = True
            brut.avertissements.append(Avertissement(
                CodeAvertissement.EXTRACTION_TRONQUEE,
                f"Seules les {config.pages_max} premières pages sur {total} ont été lues.",
                Severite.ALERTE,
            ))
        brut.metadonnees = _metadonnees(pdf)

        pages: list[_Page] = []
        etat_ocr = _EtatOcr()
        for i, page in enumerate(pages_a_lire, start=1):
            try:
                analyse = _analyser_page(page, i, config)
                if config.ocr_active and _page_image(analyse, config):
                    _lire_par_ocr(page, analyse, brut, etat_ocr, config)
                pages.append(analyse)
            except Exception:
                log.warning("Lecture de la page %s impossible", i, exc_info=True)
                brut.pages_illisibles.append(i)
            finally:
                try:
                    page.flush_cache()
                except Exception:
                    pass

    _signaler_pages(pages, brut, config)
    _construire(pages, brut, config)
    return brut


# --------------------------------------------------------------------------
# Lecture d'une page
# --------------------------------------------------------------------------

LARGEUR_MIN_GOUTTIERE = 12          # espace vide (en points) entre deux colonnes


def _zones(page) -> list[tuple[int, object]]:
    """Parties de la page à lire dans l'ordre : la page entière, ou une zone par
    colonne (colonne de gauche entière, puis celle de droite)."""
    try:
        mots = page.extract_words(x_tolerance=2, y_tolerance=3)
        zones = zones_de_lecture(mots, LARGEUR_MIN_GOUTTIERE) if mots else None
    except Exception:
        log.debug("Détection des colonnes impossible", exc_info=True)
        zones = None
    if not zones:
        return [(0, page)]
    x0p, topp, x1p, bottomp = page.bbox
    resultat = []
    for i, (x0, top, x1, bottom) in enumerate(zones):
        boite = (max(x0, x0p), max(top, topp), min(x1, x1p), min(bottom, bottomp))
        if boite[0] < boite[2] and boite[1] < boite[3]:
            resultat.append((i, page.crop(boite)))
    return resultat or [(0, page)]


def _analyser_page(page, num: int, config: ConfigExtraction) -> _Page:
    hauteur = float(page.height)
    caracteres = [c for c in page.chars if c["text"].strip()]
    items: list[_Item] = []

    tables = _tables(page)
    zones = _zones(page)
    textes_bruts: list[str] = []
    for ordre, zone in zones:
        lignes_zone = zone.extract_text_lines(strip=True, return_chars=True)
        textes_bruts += [l["text"] for l in lignes_zone]
        for l in lignes_zone:
            if _dans_une_table(l, tables):
                continue
            chars = [c for c in l["chars"] if c["text"].strip()]
            if not chars:
                continue
            # arabe : pdfplumber donne les lettres de gauche à droite (à l'envers)
            texte_brut = texte_ligne_pdf(l["chars"]) or l["text"]
            puce, texte = detecter_puce(texte_brut)
            if not texte:
                continue
            taille = Counter(round(c["size"] * 2) / 2 for c in chars).most_common(1)[0][0]
            gras = sum(1 for c in chars if _RE_GRAS.search(c.get("fontname", "") or "")) / len(chars) >= 0.8
            items.append(_Item(
                page=num, genre="ligne", texte=texte,
                top=float(l["top"]), bottom=float(l["bottom"]),
                taille=float(taille), gras=gras, puce=puce,
                zone=l["top"] < _ZONE_HAUT * hauteur or l["bottom"] > _ZONE_BAS * hauteur,
                ordre=ordre,
            ))
    for bbox, texte in tables:
        # un tableau qui se répète en haut / bas de page est un en-tête (ex. cartouche
        # « Référence / Date / Révision / Page ») : zone plus large que pour les lignes
        items.append(_Item(
            page=num, genre="table", texte=texte, top=bbox[1], bottom=bbox[3],
            zone=bbox[1] < 0.2 * hauteur or bbox[3] > 0.8 * hauteur,
            ordre=_zone_du_tableau(bbox, zones),
        ))
    items.sort(key=lambda it: (it.ordre, it.top, it.bottom))

    graphique = False
    if len(caracteres) < config.seuil_page_sans_texte:
        graphique = len(page.curves) + len(page.rects) + len(page.lines) > 20
    return _Page(
        num=num, items=items, nb_caracteres=len(caracteres),
        couverture_images=_couverture_images(page),
        texte_brut="\n".join(textes_bruts),
        graphique=graphique,
    )


def _zone_du_tableau(bbox, zones) -> int:
    """Zone de lecture qui contient le centre du tableau (0 sans colonnes)."""
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    for ordre, zone in zones:
        x0, top, x1, bottom = zone.bbox
        if x0 <= cx <= x1 and top <= cy <= bottom:
            return ordre
    return min((ordre for ordre, zone in zones if zone.bbox[1] >= bbox[1]), default=zones[-1][0])


def _tables(page) -> list[tuple[tuple, str]]:
    resultat = []
    aire_page = float(page.width) * float(page.height)
    try:
        if not page.lines and not page.rects:
            return resultat          # pas de traits : pas de tableau quadrillé
        for t in page.find_tables():
            x0, top, x1, bottom = t.bbox
            if aire_page and (x1 - x0) * (bottom - top) > 0.6 * aire_page:
                continue  # faux positif : quadrillage de mise en page / diagramme
            rows = t.extract()
            lignes = []
            for row in rows:
                cellules = [" ".join(nettoyer_texte(c or "").split()) for c in row]
                cellules = [c for c in cellules if c]
                if cellules:
                    lignes.append(" | ".join(cellules))
            nb_cols = max((len(r) for r in rows), default=0)
            if len(lignes) >= 2 and nb_cols >= 2:
                resultat.append((t.bbox, "\n".join(lignes)))
    except Exception:
        log.debug("Détection de tableaux impossible", exc_info=True)
    return resultat


def _dans_une_table(ligne, tables, tol: float = 2.0) -> bool:
    cx = (ligne["x0"] + ligne["x1"]) / 2
    cy = (ligne["top"] + ligne["bottom"]) / 2
    return any(
        x0 - tol <= cx <= x1 + tol and top - tol <= cy <= bottom + tol
        for (x0, top, x1, bottom), _ in tables
    )


def _couverture_images(page) -> float:
    aire = float(page.width) * float(page.height)
    if not aire:
        return 0.0
    total = 0.0
    for im in page.images:
        w = max(0.0, min(im["x1"], page.width) - max(im["x0"], 0.0))
        h = max(0.0, min(im["bottom"], page.height) - max(im["top"], 0.0))
        total += w * h
    return min(1.0, total / aire)


def _metadonnees(pdf) -> dict:
    meta = {}
    brut = pdf.metadata or {}
    for cle_pdf, cle in (("Title", "titre"), ("Author", "auteur"), ("CreationDate", "date_creation")):
        v = brut.get(cle_pdf)
        if v:
            meta[cle] = str(v)[:200]
    return meta


# --------------------------------------------------------------------------
# Signalement des pages problématiques
# --------------------------------------------------------------------------

def _signaler_pages(pages: list[_Page], brut: ExtractionBrute, config: ConfigExtraction) -> None:
    for p in pages:
        if p.nb_caracteres < config.seuil_page_sans_texte:
            if p.couverture_images >= config.couverture_image_min:
                brut.pages_image_sans_texte.append(p.num)
        elif ratio_illisible(p.texte_brut) > config.seuil_illisible_page:
            brut.pages_illisibles.append(p.num)
    brut.pages_illisibles.sort()


# --------------------------------------------------------------------------
# Construction des sections
# --------------------------------------------------------------------------

def _cle_repetition(texte: str) -> str:
    return re.sub(r"\d+", "#", texte.lower()).strip()


def _retirer_en_tetes_pieds(pages: list[_Page]) -> None:
    """Retire les lignes ET les tableaux répétés en marge (en-têtes, pieds de
    page) ainsi que les numéros de page isolés."""
    n = len(pages)
    repetes: set[str] = set()
    if n >= 3:
        apparitions: dict[str, set[int]] = defaultdict(set)
        for p in pages:
            for it in p.items:
                if it.zone:
                    apparitions[_cle_repetition(it.texte)].add(p.num)
        seuil = max(3, math.ceil(0.4 * n))
        repetes = {k for k, v in apparitions.items() if len(v) >= seuil}

    def a_retirer(it: _Item) -> bool:
        if not it.zone:
            return False
        if _cle_repetition(it.texte) in repetes:
            return True
        return it.genre == "ligne" and est_numero_de_page(it.texte)

    for p in pages:
        p.items = [it for it in p.items if not a_retirer(it)]

def _commence_par_arabe(texte: str) -> bool:
    for caractere in texte.strip():
        if "\u0600" <= caractere <= "\u06FF":
            return True
        if "\u0750" <= caractere <= "\u077F":
            return True
        if "\u08A0" <= caractere <= "\u08FF":
            return True
        if "\uFB50" <= caractere <= "\uFEFF":
            return True

        if caractere.isalpha():
            return False

    return False
def _construire(pages: list[_Page], brut: ExtractionBrute, config: ConfigExtraction) -> None:
    _retirer_en_tetes_pieds(pages)
    items = [it for p in pages for it in p.items]
    if not items:
        return
    lignes = [it for it in items if it.genre == "ligne"]

    poids: Counter = Counter()
    for it in lignes:
        if not it.puce:
            poids[it.taille] += len(it.texte)
    corps = (
        taille_dominante(poids)
        or taille_dominante(Counter({l.taille: len(l.texte) for l in lignes}))
        or 10.0
    )

    grands, gras_seuls = {}, {}
    for it in lignes:
        if it.puce or not est_titre_plausible(it.texte, config.longueur_max_titre):
            continue
        if it.taille >= corps * config.ratio_titre_taille:
            grands[id(it)] = it
        elif it.gras and it.taille >= corps * 0.95 and len(it.texte) <= 80:
            gras_seuls[id(it)] = it
    if len(gras_seuls) > 0.3 * len(lignes):   # trop de gras : il ne structure rien
        gras_seuls = {}
    candidats = {**grands, **gras_seuls}
    cles = {i: (it.taille, it.gras) for i, it in candidats.items()}
    niveaux = niveaux_par_style(cles.values(), config.niveaux_max)

    constructeur = ConstructeurSections()
    titre: dict | None = None
    precedent: _Item | None = None

    def vider_titre() -> None:
        nonlocal titre
        if titre:
            constructeur.ajouter_titre(titre["texte"], titre["niveau"], titre["page"])
            titre = None

    for it in items:
        if it.genre == "table":
            vider_titre()
            constructeur.ajouter_texte(it.texte, "table", it.page)
            precedent = None
            continue
        if id(it) in candidats:
            cle = cles[id(it)]
            if (
                titre and titre["cle"] == cle and titre["page"] == it.page
                and it.top - titre["bottom"] < 0.8 * it.taille
            ):
                titre["texte"] += " " + it.texte
                titre["bottom"] = it.bottom
            else:
                vider_titre()
                titre = {"texte": it.texte, "niveau": niveaux[cle], "page": it.page,
                         "cle": cle, "bottom": it.bottom}
            precedent = None
            continue
        vider_titre()
        if it.puce:
            continuer = False
        elif precedent is None or it.debut_paragraphe:
            continuer = False
        elif precedent.page == it.page:
            if it.ocr:   # pas entre lignes comparé à la hauteur médiane de la page
                continuer = (it.top - precedent.top) <= 1.75 * it.ref
            else:
                continuer = (it.top - precedent.bottom) <= 0.4 * it.taille
        else:
            
            continuer = (precedent.texte[-1:] not in ".:;!?؟" and (it.texte[:1].islower() or _commence_par_arabe(it.texte)))
        constructeur.ajouter_texte(it.texte, "li" if it.puce else "p", it.page, continuer)
        precedent = it
    vider_titre()

    brut.sections = constructeur.terminer()
    brut.nb_titres = constructeur.nb_titres