"""Extraction TXT : décodage robuste + titres repérés (Markdown, numérotés,
soulignés, MAJUSCULES) + paragraphes recollés."""
from __future__ import annotations

import re

from app.services.extraction.models import (
    Avertissement, CodeAvertissement, ConfigExtraction, ExtractionBrute,
    ExtractionImpossible, Severite,
)
from app.services.extraction.sections import ConstructeurSections
from app.services.extraction.text_utils import (
    detecter_puce, est_titre_plausible, joindre_lignes, nettoyer_texte,
    ratio_illisible,
)

_RE_MARKDOWN = re.compile(r"^(#{1,6})\s+(\S.*?)\s*#*\s*$")
_RE_NUMEROTE = re.compile(r"^(\d+(?:\.\d+){0,3})[.)]?\s+(\S.*)$")
_RE_SEPARATEUR = re.compile(r"^([=\-_*~])\1{2,}$")


def decoder(contenu: bytes) -> tuple[str, str]:
    """Retourne (texte, encodage). UTF-8 d'abord, puis Windows-1252 (fichiers
    créés avec le Bloc-notes), UTF-16 si BOM."""
    if contenu.startswith(b"\xef\xbb\xbf"):
        return contenu[3:].decode("utf-8", errors="replace"), "utf-8"
    if contenu.startswith((b"\xff\xfe", b"\xfe\xff")):
        return contenu.decode("utf-16", errors="replace"), "utf-16"
    if b"\x00" in contenu[:4096]:
        raise ExtractionImpossible(
            CodeAvertissement.FICHIER_CORROMPU,
            "Le fichier contient des données binaires : ce n'est pas un fichier texte.",
        )
    try:
        return contenu.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return contenu.decode("cp1252", errors="replace"), "cp1252"


def _titre(ligne: str, precedent_vide: bool, suivant: str, config: ConfigExtraction):
    """(niveau, texte) si la ligne est un titre, sinon (None, "")."""
    m = _RE_MARKDOWN.match(ligne)
    if m:
        return len(m.group(1)), m.group(2)
    if not precedent_vide or not est_titre_plausible(ligne, config.longueur_max_titre):
        return None, ""
    if len(suivant) >= 3 and _RE_SEPARATEUR.match(suivant) and suivant[0] in "=-":
        return (1 if suivant[0] == "=" else 2), ligne          # « Titre » souligné
    if suivant == "":                                          # titre isolé
        m = _RE_NUMEROTE.match(ligne)
        if m:
            return m.group(1).count(".") + 1, ligne
        lettres = [c for c in ligne if c.isalpha()]
        if len(lettres) >= 3 and ligne.upper() == ligne:
            return 1, ligne
    return None, ""


def extraire_txt(contenu: bytes, config: ConfigExtraction) -> ExtractionBrute:
    texte, encodage = decoder(contenu)
    brut = ExtractionBrute(metadonnees={"encodage": encodage})
    if ratio_illisible(texte) > config.seuil_illisible_page:
        brut.avertissements.append(Avertissement(
            CodeAvertissement.TEXTE_ILLISIBLE,
            "Le fichier contient beaucoup de caractères illisibles (encodage inconnu ?).",
            Severite.ALERTE,
        ))

    lignes = texte.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    constructeur = ConstructeurSections()
    paragraphe: list[str] = []

    def vider() -> None:
        if paragraphe:
            t = paragraphe[0]
            for suite in paragraphe[1:]:
                t = joindre_lignes(t, suite)
            constructeur.ajouter_texte(t, "p")
            paragraphe.clear()

    i = 0
    while i < len(lignes):
        ligne = lignes[i].strip()
        precedent_vide = i == 0 or not lignes[i - 1].strip()
        suivant = lignes[i + 1].strip() if i + 1 < len(lignes) else ""
        i += 1
        if not ligne or _RE_SEPARATEUR.match(ligne):
            vider()
            continue
        niveau, titre = _titre(ligne, precedent_vide, suivant, config)
        if niveau:
            vider()
            constructeur.ajouter_titre(nettoyer_texte(titre), min(niveau, config.niveaux_max))
            continue
        est_puce, t = detecter_puce(ligne)
        if est_puce:
            vider()
            constructeur.ajouter_texte(t, "li")
        else:
            paragraphe.append(nettoyer_texte(ligne))
    vider()

    brut.sections = constructeur.terminer()
    brut.nb_titres = constructeur.nb_titres
    return brut