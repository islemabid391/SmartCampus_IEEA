"""Gestion des documents officiels par les responsables (SA-41 / SA-42).

Règles :
- un responsable ne voit et ne modifie que les documents de SON établissement ;
- chaque fichier importé crée une nouvelle version ; une seule version est « courante » ;
- un document est créé en brouillon : il faut le publier pour qu'il serve aux étudiants ;
- retirer un document l'archive (rien n'est effacé : l'historique est conservé).
Chaque changement est journalisé dans `historique_document` et, pour un document publié,
une tâche de synchronisation (`tache_synchronisation`, SA-14) est créée : tout cela est fait
automatiquement par des triggers PostgreSQL (SA-48), pas par ce module.
"""

from fastapi import UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.catalogue import Formation
from app.models.document import Document, HistoriqueDocument, VersionDocument
from app.models.utilisateur import Utilisateur
from app.schemas.document import DocumentUpdate
from app.services import stockage_service


class DocumentErreur(ValueError):
    """Opération impossible dans l'état actuel du document (message affiché tel quel)."""


class DonneesInvalides(DocumentErreur):
    """Données envoyées invalides (formation d'un autre établissement, champ vide...)."""


# ---------------------------------------------------------------- lecture

def get_document(db: Session, document_id: int, responsable: Utilisateur) -> Document | None:
    """Document de l'établissement du responsable, sinon None (on ne révèle pas les autres)."""
    document = db.get(Document, document_id)
    if document is None or document.etablissement_id != responsable.etablissement_id:
        return None
    return document


def lister_documents(
    db: Session,
    responsable: Utilisateur,
    type_document: str | None = None,
    formation_id: int | None = None,
    statut_publication: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Document]:
    requete = select(Document).where(Document.etablissement_id == responsable.etablissement_id)
    if type_document is not None:
        requete = requete.where(Document.type_document == type_document)
    if formation_id is not None:
        requete = requete.where(Document.formation_id == formation_id)
    if statut_publication is not None:
        requete = requete.where(Document.statut_publication == statut_publication)
    requete = requete.order_by(Document.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(requete).all())


def get_versions(db: Session, document: Document) -> list[VersionDocument]:
    return list(db.scalars(
        select(VersionDocument)
        .where(VersionDocument.document_id == document.id)
        .order_by(VersionDocument.numero_version.desc())
    ).all())


def get_version(db: Session, document: Document, numero_version: int) -> VersionDocument | None:
    return db.scalar(
        select(VersionDocument).where(
            VersionDocument.document_id == document.id,
            VersionDocument.numero_version == numero_version,
        )
    )


def version_courante(db: Session, document: Document) -> VersionDocument | None:
    return db.scalar(
        select(VersionDocument).where(
            VersionDocument.document_id == document.id,
            VersionDocument.est_courante.is_(True),
        )
    )


# ---------------------------------------------------------------- vérifications

def _verifier_formation(db: Session, formation_id: int | None, responsable: Utilisateur) -> None:
    """La formation doit exister et appartenir à l'établissement du responsable."""
    if formation_id is None:
        return
    formation = db.get(Formation, formation_id)
    if formation is None or formation.etablissement_id != responsable.etablissement_id:
        raise DonneesInvalides("Formation introuvable dans votre établissement.")


def _signer(db: Session, responsable: Utilisateur | None) -> None:
    """Indique aux triggers (SA-48) qui fait le changement, pour la durée de la transaction."""
    if responsable is not None:
        db.execute(
            text("SELECT set_config('app.utilisateur_id', :u, true)"),
            {"u": str(responsable.id)},
        )


def lister_historique(
    db: Session, document: Document, skip: int = 0, limit: int = 100
) -> list[HistoriqueDocument]:
    """Journal des changements du document, du plus récent au plus ancien (SA-48)."""
    return list(db.scalars(
        select(HistoriqueDocument)
        .where(HistoriqueDocument.document_id == document.id)
        .order_by(HistoriqueDocument.id.desc())
        .offset(skip).limit(limit)
    ).all())


# ---------------------------------------------------------------- écriture

def _enregistrer_version(
    db: Session,
    document: Document,
    fichier: UploadFile,
    responsable: Utilisateur,
    commentaire: str | None,
) -> VersionDocument:
    """Stocke le fichier et crée la version, qui devient la version courante.

    Ne fait pas de commit : c'est la fonction appelante qui valide ou annule.
    """
    dernier = db.scalar(
        select(func.max(VersionDocument.numero_version))
        .where(VersionDocument.document_id == document.id)
    ) or 0
    numero = dernier + 1
    enregistre = stockage_service.enregistrer_fichier(fichier, document.id, numero)

    try:
        ancienne = version_courante(db, document)
        if ancienne is not None:
            ancienne.est_courante = False
            db.flush()  # une seule version courante par document (index unique)
        version = VersionDocument(
            document_id=document.id,
            importee_par_id=responsable.id,
            numero_version=numero,
            nom_fichier=enregistre.nom_origine,
            url_fichier=enregistre.chemin,
            format=enregistre.format,
            taille_octets=enregistre.taille_octets,
            empreinte=enregistre.empreinte,
            est_courante=True,
            commentaire=commentaire,
        )
        db.add(version)
        db.flush()
        return version
    except Exception:
        stockage_service.supprimer_fichier(enregistre.chemin)
        raise


def creer_document(
    db: Session,
    responsable: Utilisateur,
    fichier: UploadFile,
    titre: str,
    type_document: str,
    formation_id: int | None = None,
    langue: str | None = None,
    commentaire: str | None = None,
) -> Document:
    """Crée le document (en brouillon) et sa version 1."""
    stockage_service.extension_valide(fichier.filename)  # refuser avant d'écrire en base
    _verifier_formation(db, formation_id, responsable)
    try:
        _signer(db, responsable)
        document = Document(
            etablissement_id=responsable.etablissement_id,
            formation_id=formation_id,
            titre=titre,
            type_document=type_document,
            langue=langue,
            statut_publication="brouillon",
        )
        db.add(document)
        db.flush()  # pour obtenir document.id (nom du dossier)
        version = _enregistrer_version(db, document, fichier, responsable, commentaire)
        try:
            db.commit()
        except Exception:
            stockage_service.supprimer_fichier(version.url_fichier)
            raise
    except Exception:
        db.rollback()
        raise
    db.refresh(document)
    return document


def modifier_document(
    db: Session, document: Document, data: DocumentUpdate, responsable: Utilisateur
) -> Document:
    champs = data.model_dump(exclude_unset=True)
    if "titre" in champs and champs["titre"] is None:
        raise DonneesInvalides("Le titre ne peut pas être vide.")
    if "type_document" in champs and champs["type_document"] is None:
        raise DonneesInvalides("La catégorie ne peut pas être vide.")
    if "formation_id" in champs:
        _verifier_formation(db, champs["formation_id"], responsable)
    try:
        _signer(db, responsable)
        for champ, valeur in champs.items():
            setattr(document, champ, valeur)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(document)
    return document


def ajouter_version(
    db: Session,
    document: Document,
    fichier: UploadFile,
    responsable: Utilisateur,
    commentaire: str | None = None,
) -> VersionDocument:
    """Nouvelle version du fichier. Si le document est publié, elle remplace l'ancienne."""
    if document.statut_publication == "archive":
        raise DocumentErreur("Document retiré : republiez-le avant d'ajouter une version.")
    try:
        _signer(db, responsable)
        version = _enregistrer_version(db, document, fichier, responsable, commentaire)
        try:
            db.commit()
        except Exception:
            stockage_service.supprimer_fichier(version.url_fichier)
            raise
    except Exception:
        db.rollback()
        raise
    db.refresh(version)
    return version


def publier_document(
    db: Session, document: Document, responsable: Utilisateur | None = None
) -> Document:
    if document.statut_publication == "publie":
        raise DocumentErreur("Le document est déjà publié.")
    courante = version_courante(db, document)
    if courante is None:
        raise DocumentErreur("Aucun fichier à publier pour ce document.")
    _signer(db, responsable)
    document.statut_publication = "publie"
    document.statut = "actif"
    db.commit()
    db.refresh(document)
    return document


def retirer_document(
    db: Session, document: Document, responsable: Utilisateur | None = None
) -> Document:
    """Retire le document des informations officielles, sans rien effacer."""
    if document.statut_publication == "archive":
        raise DocumentErreur("Le document est déjà retiré.")
    _signer(db, responsable)
    document.statut_publication = "archive"
    document.statut = "archive"
    db.commit()
    db.refresh(document)
    return document