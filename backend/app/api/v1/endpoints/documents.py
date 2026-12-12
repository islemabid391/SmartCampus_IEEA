"""API de gestion des documents officiels (SA-41).

Toutes les routes sont réservées aux responsables (rôle « responsable ») ;
chacun ne voit et ne gère que les documents de son établissement.
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.models.document import Document
from app.models.utilisateur import Utilisateur
from app.schemas.document import (
    DocumentDetailResponse,
    DocumentResponse,
    DocumentUpdate,
    HistoriqueResponse,
    StatutPublication,
    TypeDocument,
    VersionResponse,
)
from app.services import document_service, stockage_service
from app.services.document_service import DocumentErreur, DonneesInvalides
from app.services.stockage_service import FichierInvalide

router = APIRouter(prefix="/documents", tags=["Documents officiels"])

DOCUMENT_INTROUVABLE = "Document introuvable."


def _document_ou_404(db: Session, document_id: int, responsable: Utilisateur) -> Document:
    document = document_service.get_document(db, document_id, responsable)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, DOCUMENT_INTROUVABLE)
    return document


def _traduire_erreur(erreur: Exception) -> HTTPException:
    """Transforme les erreurs des services en réponses HTTP claires."""
    if isinstance(erreur, (FichierInvalide, DonneesInvalides)):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(erreur))
    if isinstance(erreur, DocumentErreur):
        return HTTPException(status.HTTP_409_CONFLICT, str(erreur))
    return HTTPException(status.HTTP_409_CONFLICT, "Opération impossible. Vérifiez les données.")


def _detail(db: Session, document: Document) -> DocumentDetailResponse:
    return DocumentDetailResponse(
        **DocumentResponse.model_validate(document).model_dump(),
        versions=[VersionResponse.model_validate(v) for v in document_service.get_versions(db, document)],
    )


# --------------------------------------------------
# 1. AJOUTER UN DOCUMENT (fichier + informations)
# --------------------------------------------------

@router.post(
    "",
    response_model=DocumentDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter un document (créé en brouillon, version 1)",
)
def ajouter_document(
    fichier: UploadFile = File(..., description="Fichier PDF, DOCX ou TXT"),
    titre: str = Form(..., min_length=1, max_length=255),
    type_document: TypeDocument = Form(..., description="Catégorie du document"),
    formation_id: int | None = Form(default=None, gt=0),
    langue: str | None = Form(default=None, max_length=20),
    commentaire: str | None = Form(default=None),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    try:
        document = document_service.creer_document(
            db, responsable, fichier, titre, type_document, formation_id, langue, commentaire,
        )
    except (FichierInvalide, DocumentErreur, IntegrityError) as erreur:
        raise _traduire_erreur(erreur)
    return _detail(db, document)


# --------------------------------------------------
# 2. LISTER LES DOCUMENTS
# --------------------------------------------------

@router.get("", response_model=list[DocumentResponse], summary="Lister les documents de mon établissement")
def lister_documents(
    type_document: TypeDocument | None = Query(default=None),
    formation_id: int | None = Query(default=None, gt=0),
    statut_publication: StatutPublication | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    return document_service.lister_documents(
        db, responsable, type_document, formation_id, statut_publication, skip, limit,
    )


# --------------------------------------------------
# 3. CONSULTER UN DOCUMENT (informations + versions)
# --------------------------------------------------

@router.get("/{document_id}", response_model=DocumentDetailResponse, summary="Consulter un document")
def consulter_document(
    document_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    return _detail(db, _document_ou_404(db, document_id, responsable))


# --------------------------------------------------
# 3 bis. HISTORIQUE DES CHANGEMENTS (SA-48)
# --------------------------------------------------

@router.get(
    "/{document_id}/historique",
    response_model=list[HistoriqueResponse],
    summary="Historique des changements d'un document",
)
def historique_document(
    document_id: int = Path(gt=0),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    """Ajouts, modifications et retraits du document et de ses versions, du plus récent au plus ancien."""
    document = _document_ou_404(db, document_id, responsable)
    return document_service.lister_historique(db, document, skip=skip, limit=limit)


# --------------------------------------------------
# 4. TÉLÉCHARGER LE FICHIER D'UNE VERSION
# --------------------------------------------------

@router.get(
    "/{document_id}/versions/{numero_version}/fichier",
    response_class=FileResponse,
    summary="Télécharger le fichier d'une version",
)
def telecharger_version(
    document_id: int = Path(gt=0),
    numero_version: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    document = _document_ou_404(db, document_id, responsable)
    version = document_service.get_version(db, document, numero_version)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version introuvable.")
    chemin = stockage_service.chemin_absolu(version.url_fichier)
    if not chemin.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier absent du stockage.")
    return FileResponse(chemin, filename=version.nom_fichier)


# --------------------------------------------------
# 5. MODIFIER LES INFORMATIONS
# --------------------------------------------------

@router.patch("/{document_id}", response_model=DocumentResponse, summary="Modifier les informations d'un document")
def modifier_document(
    data: DocumentUpdate,
    document_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    document = _document_ou_404(db, document_id, responsable)
    try:
        return document_service.modifier_document(db, document, data, responsable)
    except (DocumentErreur, IntegrityError) as erreur:
        raise _traduire_erreur(erreur)


# --------------------------------------------------
# 6. NOUVELLE VERSION DU FICHIER
# --------------------------------------------------

@router.post(
    "/{document_id}/versions",
    response_model=VersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Importer une nouvelle version du fichier",
)
def nouvelle_version(
    document_id: int = Path(gt=0),
    fichier: UploadFile = File(...),
    commentaire: str | None = Form(default=None),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    document = _document_ou_404(db, document_id, responsable)
    try:
        return document_service.ajouter_version(db, document, fichier, responsable, commentaire)
    except (FichierInvalide, DocumentErreur, IntegrityError) as erreur:
        raise _traduire_erreur(erreur)


# --------------------------------------------------
# 7. PUBLIER / RETIRER
# --------------------------------------------------

@router.post("/{document_id}/publier", response_model=DocumentResponse, summary="Publier un document")
def publier_document(
    document_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    document = _document_ou_404(db, document_id, responsable)
    try:
        return document_service.publier_document(db, document, responsable)
    except DocumentErreur as erreur:
        raise _traduire_erreur(erreur)


@router.post("/{document_id}/retirer", response_model=DocumentResponse, summary="Retirer un document (archivage)")
def retirer_document(
    document_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    document = _document_ou_404(db, document_id, responsable)
    try:
        return document_service.retirer_document(db, document, responsable)
    except DocumentErreur as erreur:
        raise _traduire_erreur(erreur)