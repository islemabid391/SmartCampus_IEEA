"""Point d'entrée du service d'extraction (SA-44).

       from app.services.extraction import extraire_document, extraire_version
    resultat = extraire_document("brochure.pdf")
    resultat = extraire_version(version)      # VersionDocument importée (SA-41 / SA-42)
    resultat.statut, resultat.sections, resultat.avertissements

Les problèmes de document (corrompu, chiffré, scanné, vide...) ne lèvent
jamais d'exception : ils sont signalés dans `statut` et `avertissements`.
Seules les erreurs d'accès au fichier source (introuvable, droits) remontent.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import time
import zipfile
from pathlib import Path

from app.services.extraction.docx_extractor import extraire_docx
from app.services.extraction.models import (
    Avertissement, CodeAvertissement, ConfigExtraction, DocumentExtrait,
    ExtractionImpossible, Severite, StatutExtraction,
)
from app.services.extraction.pdf_extractor import extraire_pdf
from app.services.extraction.quality import evaluer
from app.services.extraction.txt_extractor import extraire_txt
log = logging.getLogger(__name__)

_SIGNATURE_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def detecter_format(contenu: bytes, nom_fichier: str = "") -> str:
    """Format réel d'après le contenu : "pdf", "docx", "ole" (ancien .doc ou
    Office chiffré) ou "inconnu". L'extension ne sert qu'en dernier recours."""
    extension = Path(nom_fichier).suffix.lower()
    if b"%PDF-" in contenu[:1024]:
        return "pdf"
    if contenu[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(contenu)) as z:
                if "word/document.xml" in z.namelist():
                    return "docx"
                return "inconnu"       # xlsx, pptx, zip quelconque
        except zipfile.BadZipFile:
            return "docx" if extension == ".docx" else "inconnu"
    if contenu[:8] == _SIGNATURE_OLE:
        return "ole"
    if extension in (".pdf", ".docx", ".txt"):  # TXT, ou PDF/DOCX tronqué
        return extension[1:]
    return "inconnu"


def extraire_document(
    source: bytes | str | os.PathLike,
    nom_fichier: str | None = None,
    config: ConfigExtraction | None = None,
) -> DocumentExtrait:
    """Extrait le texte structuré d'un PDF ou d'un DOCX.

    `source` : chemin du fichier ou contenu en octets (alors, passez
    `nom_fichier` pour un meilleur diagnostic).
    """
    config = config or ConfigExtraction()
    debut = time.perf_counter()
    if isinstance(source, (bytes, bytearray)):
        contenu = bytes(source)
        nom = nom_fichier or "document"
    else:
        chemin = Path(source)
        contenu = chemin.read_bytes()
        nom = nom_fichier or chemin.name

    def echec(format_: str, code: CodeAvertissement, message: str) -> DocumentExtrait:
        return DocumentExtrait(
            nom_fichier=nom, format=format_, statut=StatutExtraction.ECHEC,
            empreinte_sha256=empreinte,
            duree_ms=int((time.perf_counter() - debut) * 1000),
            avertissements=[Avertissement(code, message, Severite.ALERTE)],
        )

    empreinte = hashlib.sha256(contenu).hexdigest()
    if not contenu:
        return echec("inconnu", CodeAvertissement.FICHIER_VIDE, "Le fichier est vide (0 octet).")
    if len(contenu) > config.taille_max_octets:
        return echec(
            "inconnu", CodeAvertissement.FICHIER_TROP_VOLUMINEUX,
            f"Le fichier dépasse la taille maximale de {config.taille_max_octets // (1024 * 1024)} Mo.",
        )

    format_ = detecter_format(contenu, nom)
    if format_ == "ole":
        if "EncryptedPackage".encode("utf-16-le") in contenu:
            return echec("docx", CodeAvertissement.FICHIER_CHIFFRE,
                         "Le document Word est protégé par mot de passe : impossible de le lire.")
        return echec("inconnu", CodeAvertissement.FORMAT_NON_SUPPORTE,
                     "Ancien format Word (.doc) non supporté : enregistrez le fichier en .docx.")
    if format_ == "inconnu":
        return echec("inconnu", CodeAvertissement.FORMAT_NON_SUPPORTE,
                     "Format non supporté : seuls les fichiers PDF, DOCX et TXT sont acceptés.")

    try:
        extracteur = {"pdf": extraire_pdf, "docx": extraire_docx, "txt": extraire_txt}[format_]
        brut = extracteur(contenu, config)
    except ExtractionImpossible as exc:
        return echec(format_, exc.code, exc.message)
    except Exception:
        log.exception("Erreur inattendue pendant l'extraction de %s", nom)
        return echec(format_, CodeAvertissement.ERREUR_INATTENDUE,
                     "Erreur inattendue pendant la lecture du document.")

    statut, score, avertissements, nb_car = evaluer(brut, format_, config)
    return DocumentExtrait(
        nom_fichier=nom, format=format_, statut=statut, score_qualite=score,
        nb_pages=brut.nb_pages, nb_caracteres=nb_car, empreinte_sha256=empreinte,
        duree_ms=int((time.perf_counter() - debut) * 1000),
        sections=brut.sections if statut != StatutExtraction.ECHEC else [],
        avertissements=avertissements, metadonnees=brut.metadonnees,
    )



def extraire_version(version, config: ConfigExtraction | None = None) -> DocumentExtrait:
    """Extrait le texte du fichier d'une version importée par un responsable (SA-41 / SA-42).

    Le fichier est relu depuis le stockage (`version_document.url_fichier`) ; un fichier
    absent ou un chemin invalide donne un résultat en échec, sans exception.
    """
    from app.services import stockage_service   # import local : le service reste utilisable sans la base

    def echec(message: str) -> DocumentExtrait:
        return DocumentExtrait(
            nom_fichier=version.nom_fichier, format=version.format, statut=StatutExtraction.ECHEC,
            empreinte_sha256=version.empreinte or "",
            avertissements=[Avertissement(CodeAvertissement.FICHIER_INTROUVABLE, message, Severite.ALERTE)],
        )

    try:
        chemin = stockage_service.chemin_absolu(version.url_fichier)
    except stockage_service.FichierInvalide:
        return echec("Chemin de fichier invalide.")
    if not chemin.is_file():
        return echec("Le fichier de cette version est introuvable dans le stockage.")
    resultat = extraire_document(chemin, nom_fichier=version.nom_fichier, config=config)
    if version.empreinte and resultat.empreinte_sha256 != version.empreinte:
        resultat.avertissements.append(Avertissement(
            CodeAvertissement.EMPREINTE_DIFFERENTE,
            "Le fichier stocké ne correspond plus à celui importé (empreinte différente).",
            Severite.ALERTE,
        ))
        if resultat.statut == StatutExtraction.OK:
            resultat.statut = StatutExtraction.PARTIEL
    return resultat