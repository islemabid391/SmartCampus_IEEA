"""Stockage des fichiers importés par les responsables (SA-42).

Les fichiers sont rangés sur le disque, un dossier par document :
    storage/documents/<id du document>/v<numéro>_<code aléatoire>.<extension>

On n'utilise JAMAIS le nom envoyé par l'utilisateur pour construire le chemin
(il pourrait contenir « ../ » et écrire ailleurs sur le serveur) : le nom d'origine
est seulement enregistré dans PostgreSQL (`version_document.nom_fichier`).
"""

import hashlib
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings

TAILLE_BLOC = 1024 * 1024  # on lit le fichier par morceaux de 1 Mo


class FichierInvalide(ValueError):
    """Format refusé, fichier vide ou trop gros."""


@dataclass
class FichierEnregistre:
    chemin: str          # chemin relatif à `documents_dossier`, enregistré dans url_fichier
    nom_origine: str     # nom du fichier sur le PC du responsable
    format: str          # pdf, docx, txt
    taille_octets: int
    empreinte: str       # SHA-256 : permet de vérifier que le fichier n'a pas changé


def dossier_racine() -> Path:
    return Path(settings.documents_dossier).resolve()


def extension_valide(nom_fichier: str | None) -> str:
    """Renvoie l'extension en minuscules, ou lève FichierInvalide si elle est refusée."""
    extension = Path(nom_fichier or "").suffix.lower().lstrip(".")
    if extension not in settings.documents_formats:
        formats = ", ".join(settings.documents_formats)
        raise FichierInvalide(f"Format de fichier refusé. Formats acceptés : {formats}.")
    return extension


def enregistrer_fichier(
    fichier: UploadFile, document_id: int, numero_version: int
) -> FichierEnregistre:
    """Copie le fichier envoyé sur le disque et calcule sa taille et son empreinte."""
    extension = extension_valide(fichier.filename)
    taille_max = settings.documents_taille_max_mo * 1024 * 1024

    relatif = Path(str(document_id)) / f"v{numero_version}_{secrets.token_hex(8)}.{extension}"
    destination = dossier_racine() / relatif
    destination.parent.mkdir(parents=True, exist_ok=True)

    sha256 = hashlib.sha256()
    taille = 0
    try:
        with destination.open("wb") as sortie:
            while bloc := fichier.file.read(TAILLE_BLOC):
                taille += len(bloc)
                if taille > taille_max:
                    raise FichierInvalide(
                        f"Fichier trop volumineux (maximum {settings.documents_taille_max_mo} Mo)."
                    )
                sha256.update(bloc)
                sortie.write(bloc)
        if taille == 0:
            raise FichierInvalide("Le fichier est vide.")
    except Exception:
        destination.unlink(missing_ok=True)  # ne pas laisser de fichier à moitié écrit
        raise

    return FichierEnregistre(
        chemin=relatif.as_posix(),
        nom_origine=Path(fichier.filename or "").name[:255],
        format=extension,
        taille_octets=taille,
        empreinte=sha256.hexdigest(),
    )


def chemin_absolu(chemin_relatif: str) -> Path:
    """Chemin réel d'un fichier enregistré, en refusant toute sortie du dossier de stockage."""
    racine = dossier_racine()
    chemin = (racine / chemin_relatif).resolve()
    if not chemin.is_relative_to(racine):
        raise FichierInvalide("Chemin de fichier invalide.")
    return chemin


def supprimer_fichier(chemin_relatif: str) -> None:
    """Supprime un fichier (utilisé si l'enregistrement en base échoue)."""
    try:
        chemin_absolu(chemin_relatif).unlink(missing_ok=True)
    except FichierInvalide:
        pass