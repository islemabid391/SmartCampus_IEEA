"""Extraction DOCX : titres via styles Word, listes, tableaux, avertissements."""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.extraction.models import (
    Avertissement, CodeAvertissement, ConfigExtraction, ExtractionBrute,
    ExtractionImpossible, Severite,
)
from app.services.extraction.sections import ConstructeurSections
from app.services.extraction.text_utils import (
    est_titre_plausible, niveaux_par_style, nettoyer_texte, taille_dominante,
)

_RE_STYLE_TITRE = re.compile(r"^(?:heading|titre)\s*(\d)$", re.I)
_RE_STYLE_IGNORE = re.compile(r"^(toc\b|table of figures|table des|index\b)", re.I)


@dataclass
class _Element:
    genre: str                 # "p" | "table"
    texte: str
    niveau: int | None = None  # niveau de titre déclaré (styles / plan)
    puce: bool = False
    gras: bool = False
    taille: float | None = None


def extraire_docx(contenu: bytes, config: ConfigExtraction) -> ExtractionBrute:
    try:
        doc = Document(io.BytesIO(contenu))
    except Exception as exc:  # zip invalide, XML cassé, partie manquante...
        raise ExtractionImpossible(
            CodeAvertissement.FICHIER_CORROMPU,
            "Le fichier DOCX est corrompu ou n'est pas un document Word valide.",
        ) from exc

    brut = ExtractionBrute()
    elements = _lire_elements(doc)
    _appliquer_titres_par_defaut(elements, config)

    constructeur = ConstructeurSections()
    for e in elements:
        if e.genre == "table":
            constructeur.ajouter_texte(e.texte, "table")
        elif e.niveau is not None:
            constructeur.ajouter_titre(e.texte, min(e.niveau, config.niveaux_max))
        else:
            constructeur.ajouter_texte(e.texte, "li" if e.puce else "p")
    brut.sections = constructeur.terminer()
    brut.nb_titres = constructeur.nb_titres

    brut.metadonnees = _metadonnees(doc)
    nb_images = len(doc.inline_shapes)
    if nb_images:
        brut.metadonnees["nb_images"] = nb_images
    if _contient_zones_de_texte(doc):
        brut.avertissements.append(Avertissement(
            CodeAvertissement.ELEMENTS_NON_EXTRAITS,
            "Le document contient des zones de texte (cadres) dont le contenu "
            "n'est pas extrait : une partie du texte peut manquer.",
            Severite.ALERTE,
        ))
    return brut


# --------------------------------------------------------------------------

def _lire_elements(doc) -> list[_Element]:
    elements: list[_Element] = []
    for bloc in doc.iter_inner_content():
        if isinstance(bloc, Table):
            texte = _texte_tableau(bloc)
            if texte:
                elements.append(_Element("table", texte))
        elif isinstance(bloc, Paragraph):
            e = _lire_paragraphe(bloc)
            if e is not None:
                elements.append(e)
    return elements


def _lire_paragraphe(p: Paragraph) -> _Element | None:
    nom_style = (p.style.name if p.style is not None else "") or ""
    if _RE_STYLE_IGNORE.match(nom_style.strip()):
        return None  # table des matières : doublon des titres
    texte = nettoyer_texte(p.text)
    if not texte:
        return None
    niveau = _niveau_titre(p, nom_style)
    if niveau is not None:
        return _Element("p", " ".join(texte.split()), niveau=niveau)
    puce = _est_liste(p, nom_style)
    if puce:
        texte = "- " + texte
    runs = [r for r in p.runs if r.text.strip()]
    gras = bool(runs) and all(_est_gras(r, p) for r in runs)
    return _Element("p", texte, puce=puce, gras=gras, taille=_taille(runs, p))


def _niveau_titre(p: Paragraph, nom_style: str) -> int | None:
    nom = nom_style.strip()
    m = _RE_STYLE_TITRE.match(nom)
    if m:
        return int(m.group(1))
    if nom.lower() in ("title", "titre"):
        return 1
    # niveau hiérarchique (plan) : direct, puis hérité du style
    valeurs = p._p.xpath("./w:pPr/w:outlineLvl/@w:val")
    style = p.style
    profondeur = 0
    while not valeurs and style is not None and profondeur < 6:
        valeurs = style.element.xpath("./w:pPr/w:outlineLvl/@w:val")
        style = style.base_style
        profondeur += 1
    if valeurs:
        try:
            lvl = int(valeurs[0])
        except ValueError:
            return None
        if 0 <= lvl <= 8:      # 9 = texte normal
            return lvl + 1
    return None


def _est_liste(p: Paragraph, nom_style: str) -> bool:
    ppr = p._p.pPr
    if ppr is not None and ppr.numPr is not None:
        return True
    return nom_style.lower().startswith(("list", "liste"))


def _attribut_style(p: Paragraph, lire):
    style = p.style
    profondeur = 0
    while style is not None and profondeur < 6:
        v = lire(style)
        if v is not None:
            return v
        style = style.base_style
        profondeur += 1
    return None


def _est_gras(run, p: Paragraph) -> bool:
    if run.bold is not None:
        return bool(run.bold)
    return bool(_attribut_style(p, lambda s: s.font.bold))


def _taille(runs, p: Paragraph) -> float | None:
    for r in runs:
        if r.font.size is not None:
            return round(r.font.size.pt * 2) / 2
    t = _attribut_style(p, lambda s: s.font.size)
    return round(t.pt * 2) / 2 if t is not None else None


def _texte_tableau(table: Table) -> str:
    lignes: list[str] = []
    for row in table.rows:
        vues: set[int] = set()
        cellules: list[str] = []
        for cell in row.cells:
            if id(cell._tc) in vues:      # cellule fusionnée : même objet répété
                continue
            vues.add(id(cell._tc))
            t = " ".join(nettoyer_texte(cell.text).split())
            if t:
                cellules.append(t)
        if cellules:
            lignes.append(" | ".join(cellules))
    return "\n".join(lignes)


def _appliquer_titres_par_defaut(elements: list[_Element], config: ConfigExtraction) -> None:
    """Document sans styles de titre : détecte les paragraphes courts en gras
    ou de plus grande taille (ex. document exporté ou saisi à la main)."""
    if any(e.niveau is not None for e in elements):
        return
    paragraphes = [e for e in elements if e.genre == "p" and not e.puce]
    if not paragraphes:
        return
    poids: Counter = Counter()
    for e in paragraphes:
        if e.taille is not None:
            poids[e.taille] += len(e.texte)
    corps = taille_dominante(poids)

    candidats: list[_Element] = []
    for e in paragraphes:
        if not est_titre_plausible(e.texte, 100):
            continue
        plus_grand = corps is not None and e.taille is not None and e.taille >= corps * 1.15
        if plus_grand or e.gras:
            candidats.append(e)
    # si presque tout est en gras, le gras ne signifie rien
    if len(candidats) > 0.4 * len(paragraphes):
        candidats = [
            e for e in candidats
            if corps is not None and e.taille is not None and e.taille >= corps * 1.15
        ]
    if not candidats:
        return
    cles = {id(e): (e.taille if e.taille is not None else (corps or 0.0), e.gras) for e in candidats}
    niveaux = niveaux_par_style(cles.values(), config.niveaux_max)
    for e in candidats:
        e.niveau = niveaux[cles[id(e)]]


def _metadonnees(doc) -> dict:
    cp = doc.core_properties
    meta = {}
    if cp.title:
        meta["titre"] = cp.title
    if cp.author:
        meta["auteur"] = cp.author
    if cp.created:
        meta["date_creation"] = cp.created.isoformat()
    return meta


def _contient_zones_de_texte(doc) -> bool:
    return bool(doc.element.body.xpath(".//w:txbxContent"))
