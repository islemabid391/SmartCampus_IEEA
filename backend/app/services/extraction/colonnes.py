"""Ordre de lecture : colonnes et sens de l'arabe (SA-44).

Partagé par l'extraction PDF (positions en points) et l'OCR (positions en pixels).
Un « mot » est un dict avec x0, x1, top, bottom et text.

- `zones_de_lecture` découpe une page à colonnes en zones à lire dans l'ordre :
  colonne de gauche entière, puis celle de droite (de droite à gauche pour l'arabe),
  un titre ou un pied de page sur toute la largeur restant à sa place.
  Un tableau n'est PAS pris pour des colonnes : une colonne de montants est étroite,
  et chaque montant doit rester sur la ligne de son libellé.
- `texte_ligne_pdf` remet une ligne arabe d'un PDF dans le sens de lecture.
"""
from __future__ import annotations

import statistics

from app.services.extraction.text_utils import est_caractere_arabe

LIGNES_MIN_PAR_COLONNE = 6
PART_MAX_LIGNES_TRAVERSANTES = 0.2   # titres et pieds de page peuvent traverser la gouttière
LARGEUR_MIN_COLONNE = 0.25           # une colonne de texte occupe au moins 25 % de la largeur


def _part_arabe(texte: str) -> float:
    lettres = [c for c in texte if c.isalpha()]
    return sum(est_caractere_arabe(c) for c in lettres) / len(lettres) if lettres else 0.0


def grouper_lignes(mots: list[dict]) -> list[list[dict]]:
    """Mots à la même hauteur -> lignes, de haut en bas. La ponctuation, plus petite
    et plus basse que les lettres, reste dans sa ligne (centre vertical)."""
    lignes: list[dict] = []
    for mot in sorted(mots, key=lambda m: (m["top"], m["x0"])):
        centre = (mot["top"] + mot["bottom"]) / 2
        cible = next((l for l in reversed(lignes[-3:]) if l["top"] <= centre <= l["bottom"]), None)
        if cible is None:
            lignes.append({"top": mot["top"], "bottom": mot["bottom"], "mots": [mot]})
        else:
            cible["mots"].append(mot)
            if mot["bottom"] - mot["top"] > (cible["bottom"] - cible["top"]) * 0.6:
                cible["top"] = min(cible["top"], mot["top"])
                cible["bottom"] = max(cible["bottom"], mot["bottom"])
    lignes.sort(key=lambda l: l["top"])
    return [sorted(l["mots"], key=lambda m: m["x0"]) for l in lignes]


def _colonne_de_texte(lignes: list[list[dict]], milieu: float, largeur: float, gauche: bool) -> bool:
    largeurs = []
    for ligne in lignes:
        partie = [m for m in ligne if (m["x1"] <= milieu if gauche else m["x0"] >= milieu)]
        if partie:
            largeurs.append(max(m["x1"] for m in partie) - min(m["x0"] for m in partie))
    return (len(largeurs) >= LIGNES_MIN_PAR_COLONNE
            and statistics.median(largeurs) >= largeur * LARGEUR_MIN_COLONNE)


def gouttieres(lignes: list[list[dict]], largeur_min: float) -> list[float]:
    """Positions x des couloirs verticaux vides entre colonnes (0, 1 ou 2)."""
    mots = [m for l in lignes for m in l]
    if len(lignes) < LIGNES_MIN_PAR_COLONNE or not mots:
        return []
    x_min = min(m["x0"] for m in mots)
    x_max = max(m["x1"] for m in mots)
    largeur = x_max - x_min
    pas = max(1.0, largeur / 600)
    tolerance = max(1, int(len(lignes) * PART_MAX_LIGNES_TRAVERSANTES))

    vides, x = [], x_min + largeur * 0.1
    while x < x_max - largeur * 0.1:
        if sum(1 for l in lignes if any(m["x0"] < x < m["x1"] for m in l)) <= tolerance:
            vides.append(x)
        x += pas
    bandes: list[tuple[float, float]] = []
    for x in vides:
        if bandes and x - bandes[-1][1] <= pas * 1.5:
            bandes[-1] = (bandes[-1][0], x)
        else:
            bandes.append((x, x))

    retenues: list[float] = []
    for debut, fin in sorted(bandes, key=lambda b: b[0] - b[1]):        # les plus larges d'abord
        if fin - debut < largeur_min:
            break
        milieu = (debut + fin) / 2
        if any(abs(milieu - r) < largeur * 0.15 for r in retenues):
            continue
        if _colonne_de_texte(lignes, milieu, largeur, True) and _colonne_de_texte(lignes, milieu, largeur, False):
            retenues.append(milieu)
        if len(retenues) == 2:
            break
    return sorted(retenues)


def zones_de_lecture(mots: list[dict], largeur_min_gouttiere: float) -> list[tuple[float, float, float, float]] | None:
    """Rectangles (x0, top, x1, bottom) à lire dans l'ordre, ou None sans colonnes."""
    lignes = grouper_lignes(mots)
    separations = gouttieres(lignes, largeur_min_gouttiere)
    if not separations:
        return None
    rtl = _part_arabe(" ".join(m["text"] for m in mots)) > 0.5
    x_min = min(m["x0"] for m in mots) - 1
    x_max = max(m["x1"] for m in mots) + 1
    bornes = [x_min, *separations, x_max]

    zones: list[tuple[float, float, float, float]] = []
    bloc: list[list[dict]] = []          # lignes à colonnes en attente

    def vider() -> None:
        if not bloc:
            return
        haut = min(m["top"] for l in bloc for m in l) - 1
        bas = max(m["bottom"] for l in bloc for m in l) + 1
        colonnes = [(bornes[i], haut, bornes[i + 1], bas) for i in range(len(bornes) - 1)]
        zones.extend(reversed(colonnes) if rtl else colonnes)
        bloc.clear()

    for ligne in lignes:
        if any(m["x0"] < g < m["x1"] for m in ligne for g in separations):
            vider()                                                   # titre sur toute la largeur
            zones.append((x_min, min(m["top"] for m in ligne) - 1, x_max, max(m["bottom"] for m in ligne) + 1))
        else:
            bloc.append(ligne)
    vider()
    return zones


def ordre_lecture(mots: list[dict], largeur_min_gouttiere: float) -> list[list[list[dict]]] | None:
    """Pour l'OCR : mots regroupés en [zone][ligne][mot] dans l'ordre de lecture,
    ou None si la page n'a pas de colonnes."""
    zones = zones_de_lecture(mots, largeur_min_gouttiere)
    if zones is None:
        return None
    restants = list(mots)
    resultat = []
    for x0, top, x1, bottom in zones:
        dedans = [m for m in restants if x0 <= (m["x0"] + m["x1"]) / 2 <= x1
                  and top <= (m["top"] + m["bottom"]) / 2 <= bottom]
        if dedans:
            ids = {id(m) for m in dedans}
            restants = [m for m in restants if id(m) not in ids]
            resultat.append(grouper_lignes(dedans))
    if restants:                                         # sécurité : rien ne se perd
        resultat.append(grouper_lignes(restants))
    return resultat


def texte_ligne_ocr(mots: list[dict]) -> str:
    """Ligne OCR : Tesseract donne les lettres dans le bon sens ; une ligne surtout
    arabe se lit de droite à gauche."""
    textes = [m["text"] for m in sorted(mots, key=lambda m: m["x0"])]
    if _part_arabe(" ".join(textes)) > 0.5:
        textes.reverse()
    return " ".join(textes)


def texte_ligne_pdf(chars: list[dict]) -> str | None:
    """Ligne de PDF contenant de l'arabe, remise dans le sens de lecture.

    pdfplumber range les caractères de gauche à droite (ordre visuel) : les lettres
    de chaque mot arabe et les mots d'une ligne arabe sont alors à l'envers. Chaque
    glyphe garde son texte (une ligature « لا » n'est pas retournée). Renvoie None
    si la ligne ne contient pas d'arabe (le texte de pdfplumber est alors gardé).
    """
    if not any(est_caractere_arabe(c) for ch in chars for c in ch["text"]):
        return None
    mots: list[list[dict]] = []
    precedent = None
    vus: set[tuple] = set()
    for ch in sorted(chars, key=lambda c: c["x0"]):
        if not ch["text"].strip():
            precedent = None
            continue
        cle = (ch["text"], round(ch["x0"], 1), round(ch.get("top", 0), 1))
        if cle in vus:                 # glyphe en double au même endroit (fréquent pour لا)
            continue
        vus.add(cle)
        ecart = ch["x0"] - precedent["x1"] if precedent else 0
        if precedent is None or ecart > 0.25 * max(ch.get("size", 10), 1):
            mots.append([])
        mots[-1].append(ch)
        precedent = ch
    textes = []
    for mot in mots:
        texte = "".join(c["text"] for c in mot)
        arabe = any(est_caractere_arabe(c) for c in texte) and not any(c.isdigit() or c.isascii() and c.isalpha() for c in texte)
        textes.append("".join(c["text"] for c in reversed(mot)) if arabe else texte)
    if _part_arabe(" ".join(textes)) > 0.5:
        textes.reverse()
    return " ".join(textes)