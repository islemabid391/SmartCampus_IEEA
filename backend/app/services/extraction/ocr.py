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


# def preparer_image(img):
#     """Niveaux de gris, fond sombre inversé, contraste étiré."""
#     from PIL import ImageOps, ImageStat
#     gris = ImageOps.grayscale(img)
#     if ImageStat.Stat(gris).mean[0] < 110:
#         gris = ImageOps.invert(gris)
#     return ImageOps.autocontrast(gris, cutoff=1)
from PIL import Image, ImageOps

# def preparer_image(img: Image.Image) -> Image.Image:
#     # Conversion en niveaux de gris
#     gris = img.convert("L")

#     # Amélioration du contraste
#     gris = ImageOps.autocontrast(gris, cutoff=1)

#     # Si l'image est globalement sombre, inversion
#     if sum(gris.get_flattened_data()) / (gris.width * gris.height) < 110:
#         gris = ImageOps.invert(gris)

#     return gris

def preparer_image(img: Image.Image) -> Image.Image:
    """
    Préserve les informations de couleur pour améliorer l'OCR
    des documents contenant du texte clair sur fond coloré.
    """
    return img.convert("RGB")



# def ocr_image(img, commande: str, langues: str, config: ConfigExtraction) -> ResultatOcr:
#     tampon = io.BytesIO()
#     preparer_image(img).save(tampon, format="PNG")
#     cp = subprocess.run(
#         [commande, "stdin", "stdout", "-l", langues, "--psm", "3",
#          "--dpi", str(config.ocr_dpi), "tsv"],
#         input=tampon.getvalue(), capture_output=True, timeout=config.ocr_timeout_s,
#     )
#     if cp.returncode != 0:
#         raise RuntimeError(cp.stderr.decode("utf-8", errors="replace")[:300])
#     return _lire_tsv(cp.stdout.decode("utf-8", errors="replace"), config)

def ocr_image(
    img,
    commande: str,
    langues: str,
    config: ConfigExtraction,
    psm: int = 3,
    decalage_y_px: int = 0,) -> ResultatOcr:
    """
    Exécute Tesseract sur une image.

    psm : mode de segmentation Tesseract (3 par défaut).
    decalage_y_px : décalage vertical du recadrage, en pixels.
    """
    tampon = io.BytesIO()
    preparer_image(img).save(tampon, format="PNG")

    cp = subprocess.run(
        [
            commande,
            "stdin",
            "stdout",
            "-l",
            langues,
            "--psm",
            str(psm),
            "--dpi",
            str(config.ocr_dpi),
            "tsv",
        ],
        input=tampon.getvalue(),
        capture_output=True,
        timeout=config.ocr_timeout_s,
    )

    if cp.returncode != 0:
        raise RuntimeError(
            cp.stderr.decode("utf-8", errors="replace")[:300]
        )

    return _lire_tsv(
        cp.stdout.decode("utf-8", errors="replace"),
        config,
        decalage_y_px=decalage_y_px,
    )


# def _lire_tsv(tsv: str, config: ConfigExtraction) -> ResultatOcr:
#     facteur = 72.0 / config.ocr_dpi
#     lignes: dict[tuple[int, int, int], list[tuple[str, int, int, int]]] = {}
#     confiances: list[float] = []
#     for row in tsv.splitlines()[1:]:
#         c = row.split("\t", 11)
#         if len(c) < 12 or c[0] != "5":          # niveau 5 = mot
#             continue
#         texte = c[11].strip()
#         try:
#             conf = float(c[10])
#             gauche, haut, hauteur = int(c[6]), int(c[7]), int(c[9])
#             cle = (int(c[2]), int(c[3]), int(c[4]))   # bloc, paragraphe, ligne
#         except ValueError:
#             continue
#         if not texte or conf < 0:
#             continue
#         confiances.append(conf)
#         if conf < config.ocr_confiance_min:
#             continue
#         lignes.setdefault(cle, []).append((texte, gauche, haut, hauteur))

#     resultat: list[LigneOcr] = []
#     precedent: int | None = None   # numéro du bloc précédent
#     nb_car = 0
#     for (bloc, par, _), mots in lignes.items():   # ordre de lecture de Tesseract
#         #mots.sort(key=lambda m: m[1])
#         texte = " ".join(m[0] for m in mots)
#         if sum(ch.isalnum() for ch in texte) < 2:
#             continue
#         hauteurs = [m[3] for m in mots if sum(ch.isalpha() for ch in m[0]) >= 3] or [m[3] for m in mots]
#         top = min(m[2] for m in mots)
#         bottom = max(m[2] + m[3] for m in mots)
#         resultat.append(LigneOcr(
#             texte=texte, top=top * facteur, bottom=bottom * facteur,
#             taille=statistics.median(hauteurs) * facteur,
#             debut_paragraphe=precedent != bloc,
#         ))
#         precedent = bloc
#         nb_car += len(texte)
#     moyenne = round(sum(confiances) / len(confiances), 1) if confiances else 0.0
#     return ResultatOcr(resultat, moyenne, nb_car)

def _lire_tsv(
    tsv: str,
    config: ConfigExtraction,
    decalage_y_px: int = 0,
) -> ResultatOcr:
    facteur = 72.0 / config.ocr_dpi

    lignes: dict[
        tuple[int, int, int],
        list[tuple[str, int, int, int]]
    ] = {}

    confiances: list[float] = []

    for row in tsv.splitlines()[1:]:
        c = row.split("\t", 11)

        if len(c) < 12 or c[0] != "5":
            continue

        texte = c[11].strip()

        try:
            conf = float(c[10])
            gauche = int(c[6])
            haut = int(c[7])
            hauteur = int(c[9])
            cle = (int(c[2]), int(c[3]), int(c[4]))
        except ValueError:
            continue

        if not texte or conf < 0:
            continue

        confiances.append(conf)

        if conf < config.ocr_confiance_min:
            continue

        lignes.setdefault(cle, []).append(
            (texte, gauche, haut, hauteur)
        )

    resultat: list[LigneOcr] = []
    precedent: int | None = None
    nb_car = 0

    for (bloc, par, _), mots in lignes.items():
        texte = " ".join(m[0] for m in mots)

        if sum(ch.isalnum() for ch in texte) < 2:
            continue

        hauteurs = [
            m[3]
            for m in mots
            if sum(ch.isalpha() for ch in m[0]) >= 3
        ] or [m[3] for m in mots]

        top = min(m[2] for m in mots) + decalage_y_px
        bottom = max(m[2] + m[3] for m in mots) + decalage_y_px

        resultat.append(
            LigneOcr(
                texte=texte,
                top=top * facteur,
                bottom=bottom * facteur,
                taille=statistics.median(hauteurs) * facteur,
                debut_paragraphe=precedent != bloc,
            )
        )

        precedent = bloc
        nb_car += len(texte)

    moyenne = (
        round(sum(confiances) / len(confiances), 1)
        if confiances
        else 0.0
    )

    return ResultatOcr(resultat, moyenne, nb_car)
