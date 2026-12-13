"""OCR des pages images avec Tesseract (binaire externe, appelé en sous-processus).

Aucune dépendance Python supplémentaire (Pillow est déjà installé avec
pdfplumber). Tesseract est cherché : variable d'environnement TESSERACT_CMD,
puis le PATH, puis les emplacements habituels de Windows.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

from app.services.extraction.colonnes import ordre_lecture, texte_ligne_ocr
from app.services.extraction.models import ConfigExtraction

_CHEMINS_WINDOWS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


@dataclass
class LigneOcr:
    texte: str
    top: float               # en points PDF (1/72 pouce), comme les lignes de texte
    bottom: float
    taille: float            # hauteur de ligne en points : sert à repérer les titres
    debut_paragraphe: bool   # première ligne d'un nouveau bloc (colonne, encadré...)


@dataclass
class ResultatOcr:
    lignes: list[LigneOcr]
    confiance_moyenne: float   # 0 à 100
    nb_caracteres: int
    lignes_recuperees: int = 0  # lignes oubliées par Tesseract puis relues


@lru_cache(maxsize=1)
def trouver_tesseract() -> str | None:
    candidats = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract"), *_CHEMINS_WINDOWS]
    for c in candidats:
        if c and Path(c).is_file():
            return c
    return None


@lru_cache(maxsize=4)
def langues_installees(commande: str) -> frozenset[str]:
    try:
        sortie = subprocess.run(
            [commande, "--list-langs"], capture_output=True, timeout=30,
            text=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    texte = (sortie.stdout or "") + "\n" + (sortie.stderr or "")
    return frozenset(l.strip() for l in texte.splitlines() if re.fullmatch(r"[A-Za-z0-9_]+", l.strip()))


def choisir_langues(demandees: str, installees: frozenset[str]) -> tuple[str, list[str]]:
    """(langues utilisables « fra+eng », langues demandées mais absentes)."""
    voulues = [l for l in demandees.split("+") if l]
    dispo = [l for l in voulues if l in installees]
    manquantes = [l for l in voulues if l not in installees]
    if not dispo and "eng" in installees:
        dispo = ["eng"]
    return "+".join(dispo), manquantes

def preparer_image(img: Image.Image) -> Image.Image:
    """
    Préserve les informations de couleur pour améliorer l'OCR
    des documents contenant du texte clair sur fond coloré.
    """
    return img.convert("RGB")


def _tesseract(image: Image.Image, commande: str, langues: str, config: ConfigExtraction, psm: int) -> str:
    """Lance Tesseract sur une image et renvoie sa sortie TSV."""
    tampon = io.BytesIO()
    image.save(tampon, format="PNG")
    cp = subprocess.run(
        [commande, "stdin", "stdout", "-l", langues, "--psm", str(psm),
         "--dpi", str(config.ocr_dpi), "tsv"],
        input=tampon.getvalue(),
        capture_output=True,
        timeout=config.ocr_timeout_s,
    )
    if cp.returncode != 0:
        raise RuntimeError(cp.stderr.decode("utf-8", errors="replace")[:300])
    return cp.stdout.decode("utf-8", errors="replace")


def _corriger_chiffres_second_passage(
    image: Image.Image,
    mots: list[dict],
    commande: str,
    langues: str,
    config: ConfigExtraction,
) -> None:
    """Corrige les chiffres ambigus sans modifier les mots arabes."""
    parties = langues.split("+")
    if "ara" not in parties or "eng" not in parties:
        return
    if parties.index("ara") > parties.index("eng"):
        return

    # La seconde passe privil?gie le fran?ais et l'anglais.
    secondaires = [l for l in parties if l != "ara"]
    secondaires.append("ara")
    langues_secondaires = "+".join(secondaires)

    try:
        tsv = _tesseract(
            image, commande, langues_secondaires, config, psm=3
        )
        candidats, _ = _mots_tsv(tsv, config)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return

    for mot in mots:
        texte = mot["text"]

        # Seuls les chiffres isol?s ou les tokens num?riques sont concern?s.
        if not texte.isdigit():
            continue

        meilleur = None
        meilleur_recouvrement = 0.0

        for candidat in candidats:
            autre = candidat["text"]
            if not autre.isdigit() or len(autre) <= len(texte):
                continue

            intersection_x = max(
                0,
                min(mot["x1"], candidat["x1"])
                - max(mot["x0"], candidat["x0"]),
            )
            intersection_y = max(
                0,
                min(mot["bottom"], candidat["bottom"])
                - max(mot["top"], candidat["top"]),
            )
            intersection = intersection_x * intersection_y

            aire = max(
                1,
                (mot["x1"] - mot["x0"])
                * (mot["bottom"] - mot["top"]),
            )
            recouvrement = intersection / aire

            if recouvrement > meilleur_recouvrement:
                meilleur = candidat
                meilleur_recouvrement = recouvrement

        if meilleur is not None and meilleur_recouvrement >= 0.5:
            mot["text"] = meilleur["text"]


def ocr_image(
    img,
    commande: str,
    langues: str,
    config: ConfigExtraction,
    psm: int = 3,
    decalage_y_px: int = 0,
    recuperer: bool = True,
) -> ResultatOcr:
    """
    Exécute Tesseract sur une image.

    psm : mode de segmentation Tesseract (3 par défaut).
    decalage_y_px : décalage vertical du recadrage, en pixels.
    recuperer : relit les lignes que Tesseract a oubliées (filet de sécurité).
    """
    image = preparer_image(img)
    tsv = _tesseract(image, commande, langues, config, psm)
    mots, confiances = _mots_tsv(tsv, config)
    recuperes: list[dict] = []
    if recuperer and psm == 3:
        # relit les zones encrées sans mot fiable : lignes oubliées par Tesseract,
        # ou lues avec une confiance trop faible (selon la version de Tesseract)
        recuperes = _recuperer(image, mots, commande, langues, config)
        confiances += [m["conf"] for m in recuperes]   
    if recuperer and psm == 3:
        _corriger_chiffres_second_passage(
            image, mots, commande, langues, config
        )

    return _resultat(mots + recuperes, confiances, config, decalage_y_px)


def _lire_tsv(tsv: str, config: ConfigExtraction, decalage_y_px: int = 0) -> ResultatOcr:
    """Sortie TSV de Tesseract -> lignes (sans filet de sécurité)."""
    mots, confiances = _mots_tsv(tsv, config)
    return _resultat(mots, confiances, config, decalage_y_px)


def _mots_tsv(tsv: str, config: ConfigExtraction, dx: int = 0, dy: int = 0) -> tuple[list[dict], list[float]]:
    """Mots reconnus (niveau 5), en pixels, et toutes les confiances (même des mots écartés)."""
    mots: list[dict] = []
    confiances: list[float] = []
    for row in tsv.splitlines()[1:]:
        c = row.split("\t", 11)
        if len(c) < 12 or c[0] != "5":                 # niveau 5 = mot
            continue
        texte = c[11].strip()
        try:
            conf = float(c[10])
            gauche, haut, largeur, hauteur = int(c[6]) + dx, int(c[7]) + dy, int(c[8]), int(c[9])
            cle = (int(c[2]), int(c[3]), int(c[4]))     # bloc, paragraphe, ligne
        except ValueError:
            continue
        if not texte or conf < 0:
            continue
        confiances.append(conf)
        if conf < config.ocr_confiance_min:
            continue
        mots.append({"text": texte, "x0": gauche, "x1": gauche + largeur, "top": haut,
                     "bottom": haut + hauteur, "conf": conf, "cle": cle, "recupere": False})
    return mots, confiances


def _ligne_ocr(mots: list[dict], texte: str, facteur: float, decalage_y_px: int, debut: bool) -> LigneOcr:
    hauteurs = [m["bottom"] - m["top"] for m in mots if sum(ch.isalpha() for ch in m["text"]) >= 3] \
        or [m["bottom"] - m["top"] for m in mots]
    return LigneOcr(
        texte=texte,
        top=(min(m["top"] for m in mots) + decalage_y_px) * facteur,
        bottom=(max(m["bottom"] for m in mots) + decalage_y_px) * facteur,
        taille=statistics.median(hauteurs) * facteur,
        debut_paragraphe=debut,
    )


def _resultat(mots: list[dict], confiances: list[float], config: ConfigExtraction,
              decalage_y_px: int = 0) -> ResultatOcr:
    """Mots -> lignes dans l'ordre de lecture.

    Colonnes nettes (même alignées comme un tableau, que Tesseract découpe mal) :
    colonne après colonne. Sinon : ordre de lecture de Tesseract (blocs).
    """
    facteur = 72.0 / config.ocr_dpi
    lignes: list[LigneOcr] = []
    recuperees = 0                                       # lignes finales contenant un mot relu
    zones = ordre_lecture(mots, largeur_min_gouttiere=12 * config.ocr_dpi / 72) if mots else None
    if zones is not None:
        for zone in zones:
            for i, ligne in enumerate(zone):
                texte = texte_ligne_ocr(ligne)
                if sum(ch.isalnum() for ch in texte) >= 2:
                    lignes.append(_ligne_ocr(ligne, texte, facteur, decalage_y_px, debut=i == 0))
                    recuperees += any(m["recupere"] for m in ligne)
    else:
        par_ligne: dict[tuple, list[dict]] = {}
        for m in mots:                                   # ordre de lecture de Tesseract
            par_ligne.setdefault(m["cle"], []).append(m)
        ordonnees = [l for l in par_ligne.values() if not l[0]["recupere"]]
        completees: set[int] = set()
        for recuperee in (l for l in par_ligne.values() if l[0]["recupere"]):
            hote = _ligne_hote(recuperee, ordonnees)
            if hote is not None:                         # mot relu au milieu d'une ligne existante
                hote.extend(recuperee)
                completees.add(id(hote))
            else:                                        # ligne entière oubliée
                ordonnees.insert(_position(recuperee, ordonnees), recuperee)
        precedent = None
        for ligne in ordonnees:
            texte = texte_ligne_ocr(ligne) if id(ligne) in completees else " ".join(m["text"] for m in ligne)
            if sum(ch.isalnum() for ch in texte) < 2:
                continue
            bloc = ligne[0]["cle"][0]
            debut = precedent != bloc and not ligne[0]["recupere"]
            lignes.append(_ligne_ocr(ligne, texte, facteur, decalage_y_px, debut))
            recuperees += any(m["recupere"] for m in ligne)
            precedent = bloc if not ligne[0]["recupere"] else precedent
    moyenne = round(sum(confiances) / len(confiances), 1) if confiances else 0.0
    return ResultatOcr(lignes, moyenne, sum(len(l.texte) for l in lignes),
                       lignes_recuperees=recuperees)

def _ligne_hote(recuperee: list[dict], lignes: list[list[dict]]) -> list[dict] | None:
    """Ligne existante à la même hauteur que les mots relus (même rangée de texte)."""
    centre = sum((m["top"] + m["bottom"]) / 2 for m in recuperee) / len(recuperee)
    for ligne in lignes:
        if min(m["top"] for m in ligne) <= centre <= max(m["bottom"] for m in ligne):
            return ligne
    return None

def _position(recuperee: list[dict], lignes: list[list[dict]]) -> int:
    """Place d'une ligne récupérée : juste après la dernière ligne de la même colonne
    (qui la recouvre en largeur) située au-dessus d'elle."""
    x0 = min(m["x0"] for m in recuperee)
    x1 = max(m["x1"] for m in recuperee)
    haut = min(m["top"] for m in recuperee)
    position = None
    for i, ligne in enumerate(lignes):
        recouvre = min(x1, max(m["x1"] for m in ligne)) > max(x0, min(m["x0"] for m in ligne))
        if recouvre and min(m["top"] for m in ligne) < haut:
            position = i + 1
    if position is not None:
        return position
    return next((i for i, l in enumerate(lignes) if min(m["top"] for m in l) > haut), len(lignes))


# --------------------------------------------------------------------------
# Filet de sécurité : Tesseract oublie parfois une ligne entière sans prévenir
# (constaté sur une ligne de tarif en arabe). On cherche les zones encrées
# couvertes par aucun mot reconnu, on les relit une par une (psm 7).
# --------------------------------------------------------------------------

_SEUIL_ENCRE = 140                 # pixel plus sombre = encre
_CONFIANCE_MIN_RECUPERATION = 55
_MAX_ZONES = 40                    # par page : évite de relire une photo morceau par morceau
_CONFIANCE_SURE = 85               # relecture psm 7 jugée sûre : pas d'autre essai

def _bandes(profil: list[int], minimum: int, ecart_max: int) -> list[tuple[int, int]]:
    bandes, debut, dernier = [], None, None
    for i, valeur in enumerate(profil):
        if valeur >= minimum:
            if debut is None:
                debut = i
            dernier = i
        elif debut is not None and i - dernier > ecart_max:
            bandes.append((debut, dernier + 1))
            debut = None
    if debut is not None:
        bandes.append((debut, dernier + 1))
    return bandes


def _profil(masque: Image.Image, horizontal: bool) -> list[int]:
    """Nombre de pixels d'encre par rangée (horizontal=True) ou par colonne de pixels."""
    largeur, hauteur = masque.size
    if horizontal:
        return [round(v * largeur / 255) for v in masque.resize((1, hauteur), Image.BOX).tobytes()]
    return [round(v * hauteur / 255) for v in masque.resize((largeur, 1), Image.BOX).tobytes()]


def zones_oubliees(image: Image.Image, mots: list[dict]) -> list[tuple[int, int, int, int]]:
    """Zones encrées (x0, y0, x1, y1), en pixels, qu'aucun mot reconnu ne couvre."""
    gris = ImageOps.grayscale(image)
    hauteurs = [m["bottom"] - m["top"] for m in mots] or [40]
    hauteur_type = statistics.median(hauteurs)
    marge = max(4, int(hauteur_type * 0.3))
    masque = gris.point(lambda p: 255 if p < _SEUIL_ENCRE else 0)
    dessin = ImageDraw.Draw(masque)
    for m in mots:
        dessin.rectangle((m["x0"] - marge, m["top"] - marge, m["x1"] + marge, m["bottom"] + marge), fill=0)

    zones = []
    for y0, y1 in _bandes(_profil(masque, True), minimum=3, ecart_max=2):
        hauteur = y1 - y0
        if hauteur < 8 or hauteur > 3 * hauteur_type:
            continue                                     # poussière ou image
        bande = masque.crop((0, y0, masque.width, y1))
        for x0, x1 in _bandes(_profil(bande, False), minimum=1, ecart_max=int(hauteur * 2.5)):
            if x1 - x0 < hauteur:
                continue                                 # trop étroit pour être du texte
            densite = bande.crop((x0, 0, x1, hauteur)).resize((1, 1), Image.BOX).tobytes()[0] / 255
            if 0.02 <= densite <= 0.6:                   # ni vide, ni aplat de couleur
                zones.append((x0, y0, x1, y1))
    return zones[:_MAX_ZONES]


def _lire_morceau(image: Image.Image, zone: tuple[int, int, int, int], marge: int, psm: int,
                  commande: str, langues: str, config: ConfigExtraction) -> list[dict]:
    """Mots lus dans une zone recadrée avec une marge, aux coordonnées de la page."""
    x0, y0, x1, y1 = zone
    boite = (max(0, x0 - marge), max(0, y0 - marge), min(image.width, x1 + marge), min(image.height, y1 + marge))
    morceau = ImageOps.expand(image.crop(boite), border=20, fill="white")
    trouves, _ = _mots_tsv(_tesseract(morceau, commande, langues, config, psm=psm), config,
                           dx=boite[0] - 20, dy=boite[1] - 20)
    # le recadrage attrape parfois un bout des mots voisins, lu comme « . » : on l'écarte
    return [m for m in trouves if any(ch.isalnum() for ch in m["text"])]


def _relire(image: Image.Image, zone: tuple[int, int, int, int], commande: str, langues: str,
            config: ConfigExtraction) -> list[dict]:
    """Relit une ligne seule et garde la lecture la plus fiable.

    psm 7 (ligne de texte) d'abord ; s'il échoue ou doute, psm 13 (ligne brute) avec
    plusieurs marges : Tesseract 5.5 ne rend RIEN en psm 7 sur certaines lignes arabes,
    et psm 13 lit parfois mal selon la marge autour de la ligne.
    """
    hauteur = zone[3] - zone[1]
    essais = [(7, max(10, hauteur // 2))] + [(13, marge) for marge in (10, max(10, hauteur // 2), 30)]
    meilleure, score = [], 0.0
    for psm, marge in essais:
        trouves = _lire_morceau(image, zone, marge, psm, commande, langues, config)
        if not trouves or sum(c.isalpha() for m in trouves for c in m["text"]) < 2:
            continue
        confiance = statistics.mean(m["conf"] for m in trouves)
        if confiance > score:
            meilleure, score = trouves, confiance
        if psm == 7 and confiance >= _CONFIANCE_SURE:
            break                                        # lecture sûre : inutile d'insister
    return meilleure if score >= _CONFIANCE_MIN_RECUPERATION else []


def _recuperer(image: Image.Image, mots: list[dict], commande: str, langues: str,
               config: ConfigExtraction) -> list[dict]:
    recuperes: list[dict] = []
    for x0, y0, x1, y1 in zones_oubliees(image, mots):
        trouves = _relire(image, (x0, y0, x1, y1), commande, langues, config)
        if not trouves:
            continue
        for m in trouves:
            m["cle"] = (10_000 + y0, 0, 0)                # une ligne à part
            m["recupere"] = True
        recuperes.extend(trouves)
    return recuperes