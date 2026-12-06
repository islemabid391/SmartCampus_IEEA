"""Nettoyage de texte et détection de titres, partagés par les extracteurs."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Iterable

_RE_CID = re.compile(r"\(cid:\d+\)")
_RE_ESPACES = re.compile(r"[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
# invisibles sans utilité pour le RAG (on garde ZWNJ/ZWJ : utiles à l'arabe)
_INVISIBLES = dict.fromkeys(
    [0x00AD, 0x200B, 0x200E, 0x200F, 0xFEFF, *range(0x202A, 0x202F), *range(0x2066, 0x206A)]
)
# puce = symbole usuel, caractère d'usage privé (Wingdings...) ou « (cid:N) »
# (police symbole sans table Unicode : très fréquent dans les PDF)
_RE_PUCE_SYMBOLE = re.compile(
    r"^\s*(?:[•▪●◦‣∙·○■□✓✔►➢\-–—*\ue000-\uf8ff]|\(cid:\d+\))\s+(?=\S)"
)
_RE_PUCE_CID_DEBUT = re.compile(r"^[ \t]*\(cid:\d+\)(?=\s)", re.M)
_RE_PUCE_NUMERO = re.compile(r"^\s*(\d{1,2}[.)]|[a-zA-Z][.)])\s+\S")
# Symboles presque absents d'un document en français ou en arabe, mais typiques d'une
# police arabe à codage maison lue comme du Latin-1 (ex. « um¿m Ý‹ƒm Øó ») :
# ces pages ne contiennent pas de « (cid:n) » et doivent quand même passer par l'OCR.
_RE_SUSPECT = re.compile("[¡¢¤¥¦¨¬¯´¶¸¹¼½¾¿×÷ÐØÞðøþÝýƒˆ˜‹›ŠšŽž†‡\u2500-\u259f\u0080-\u009f]")
_RE_NUMERO_PAGE = re.compile(r"^\s*(page\s*)?\d{1,4}(\s*(/|sur|of)\s*\d{1,4})?\s*$", re.I)


def _normaliser_caractere(c: str) -> str:
    """NFKC uniquement pour les ligatures latines et les formes de présentation
    arabes (les PDF en contiennent souvent) ; les autres caractères restent
    tels quels (« ² », « … », « € » ne sont pas modifiés)."""
    o = ord(c)
    if 0xFB00 <= o <= 0xFB06 or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
        return unicodedata.normalize("NFKC", c)
    return c


def nettoyer_texte(texte: str) -> str:
    """Retire marqueurs `(cid:n)`, invisibles, caractères de contrôle et zone
    d'usage privé ; normalise les espaces. Conserve les retours à la ligne."""
    texte = _RE_CID.sub("", texte)
    texte = "".join(_normaliser_caractere(c) for c in texte)
    texte = texte.translate(_INVISIBLES)
    texte = "".join(
        c for c in texte
        if c in "\n\t" or (unicodedata.category(c) not in ("Cc", "Co", "Cs") and c != "\ufffd")
    )
    lignes = [_RE_ESPACES.sub(" ", ligne).strip() for ligne in texte.split("\n")]
    return "\n".join(lignes).strip()


def ratio_illisible(texte_brut: str) -> float:
    """Part de caractères inexploitables dans un texte brut : `(cid:n)`, U+FFFD et
    symboles de police mal codée. Un `(cid:n)` en début de ligne est une puce."""
    texte_brut = _RE_PUCE_CID_DEBUT.sub("•", texte_brut)
    if not texte_brut:
        return 0.0
    mauvais = (sum(len(m) for m in _RE_CID.findall(texte_brut)) + texte_brut.count("\ufffd")
               + len(_RE_SUSPECT.findall(texte_brut)))
    return mauvais / len(texte_brut)


def proportion_scripts(texte: str) -> dict[str, float]:
    """Répartition arabe / latin parmi les lettres du texte."""
    arabe = latin = 0
    for c in texte:
        if not c.isalpha():
            continue
        o = ord(c)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF:
            arabe += 1
        else:
            latin += 1
    total = arabe + latin
    if total == 0:
        return {"arabe": 0.0, "latin": 0.0}
    return {"arabe": round(arabe / total, 3), "latin": round(latin / total, 3)}

def est_caractere_arabe(c: str) -> bool:
    code = ord(c)

    return (
        0x0600 <= code <= 0x06FF
        or 0x0750 <= code <= 0x077F
        or 0x08A0 <= code <= 0x08FF
        or 0xFB50 <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
    )

def detecter_puce(texte_brut: str) -> tuple[bool, str]:
    """(est_puce, texte). Les puces symboliques deviennent « - » ; les listes
    numérotées gardent leur numéro."""
    m = _RE_PUCE_SYMBOLE.match(texte_brut)
    if m:
        return True, "- " + nettoyer_texte(texte_brut[m.end():])
    if _RE_PUCE_NUMERO.match(texte_brut):
        return True, nettoyer_texte(texte_brut)
    return False, nettoyer_texte(texte_brut)


def est_numero_de_page(texte: str) -> bool:
    return bool(_RE_NUMERO_PAGE.match(texte))


def est_titre_plausible(texte: str, longueur_max: int = 150) -> bool:
    t = texte.strip()
    if not t or len(t) > longueur_max:
        return False
    if sum(c.isalpha() for c in t) < 2:
        return False
    if t[-1] in ".,;" and not re.match(r"^\d+(\.\d+)*\.\s", t):
        return False
    return len(t.split()) <= 20


def joindre_lignes(avant: str, apres: str) -> str:
    """Colle deux lignes d'un même paragraphe (gère la coupure par tiret)."""
    if len(avant) >= 2 and avant.endswith("-") and avant[-2].isalpha() and apres[:1].islower():
        return avant[:-1] + apres
    return f"{avant} {apres}"


def niveaux_par_style(
    classes: Iterable[tuple[float, bool]], niveaux_max: int
) -> dict[tuple[float, bool], int]:
    """Associe à chaque classe (taille, gras) un niveau de titre : la plus
    grande taille (gras d'abord) = niveau 1, etc., plafonné à `niveaux_max`."""
    ordonnees = sorted(set(classes), key=lambda k: (-k[0], not k[1]))
    return {cle: min(i + 1, niveaux_max) for i, cle in enumerate(ordonnees)}


def taille_dominante(poids: Counter) -> float | None:
    """Taille de police la plus fréquente (pondérée par nombre de caractères)."""
    if not poids:
        return None
    return poids.most_common(1)[0][0]
