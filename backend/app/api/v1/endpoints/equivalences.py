"""Endpoints candidat pour les dossiers et matières d'équivalence (SA-70)."""

from fastapi import APIRouter, Depends, File, Form, Path, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat
from app.models.utilisateur import Utilisateur
from app.schemas.equivalence import (
    DemandeEquivalenceCreate,
    DemandeEquivalenceDetail,
    DemandeEquivalenceResume,
    DepotDocumentEquivalenceResponse,
    MatiereCandidatCreate,
    MatiereCandidatResponse,
    MatiereCandidatUpdate,
)
from app.services import equivalence_service

router = APIRouter(prefix="/me/equivalences", tags=["Équivalences (Candidat)"])


@router.post(
    "",
    response_model=DemandeEquivalenceResume,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un dossier de demande d'équivalence",
)
def creer_demande(
    payload: DemandeEquivalenceCreate,
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    return equivalence_service.creer_demande_equivalence(
        db=db,
        utilisateur=utilisateur,
        formation_id=payload.formation_id,
        diplome_origine=payload.diplome_origine,
    )


@router.get(
    "",
    response_model=list[DemandeEquivalenceResume],
    summary="Lister mes dossiers d'équivalence",
)
def lister_demandes(
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    return equivalence_service.lister_demandes_candidat(db=db, utilisateur_id=utilisateur.id)


@router.get(
    "/{demande_id}",
    response_model=DemandeEquivalenceDetail,
    summary="Consulter le détail de mon dossier d'équivalence",
)
def consulter_demande(
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    documents = equivalence_service.lister_documents_demande(db=db, demande_id=demande.id)
    matieres = equivalence_service.lister_matieres_demande(db=db, demande_id=demande.id)
    return DemandeEquivalenceDetail(
        id=demande.id,
        utilisateur_id=demande.utilisateur_id,
        formation_id=demande.formation_id,
        diplome_origine=demande.diplome_origine,
        statut=demande.statut,
        decision=demande.decision,
        date_creation=demande.date_creation,
        documents=documents,
        matieres=matieres,
    )


@router.post(
    "/{demande_id}/documents",
    response_model=DepotDocumentEquivalenceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Déposer un relevé ou programme de matières et extraire les matières",
)
def deposer_document(
    demande_id: int = Path(gt=0),
    fichier: UploadFile = File(...),
    type_document: str = Form(...),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    document, matieres, avertissements = equivalence_service.deposer_document_equivalence(
        db=db,
        demande=demande,
        utilisateur=utilisateur,
        fichier=fichier,
        type_document=type_document,
    )
    return DepotDocumentEquivalenceResponse(
        document=document,
        matieres_proposees=matieres,
        avertissements=avertissements,
    )


@router.patch(
    "/{demande_id}/matieres/{matiere_id}",
    response_model=MatiereCandidatResponse,
    summary="Corriger une matière extraite ou ajoutée",
)
def corriger_matiere(
    payload: MatiereCandidatUpdate,
    demande_id: int = Path(gt=0),
    matiere_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    champs = payload.model_fields_set
    return equivalence_service.corriger_matiere_candidat(
        db=db,
        demande_id=demande.id,
        matiere_id=matiere_id,
        intitule=payload.intitule if "intitule" in champs else None,
        description=payload.description if "description" in champs else None,
        credits=payload.credits if "credits" in champs else None,
        volume_horaire=payload.volume_horaire if "volume_horaire" in champs else None,
        note=payload.note if "note" in champs else None,
        modifier_description="description" in champs,
        modifier_credits="credits" in champs,
        modifier_volume="volume_horaire" in champs,
        modifier_note="note" in champs,
    )


@router.post(
    "/{demande_id}/matieres",
    response_model=MatiereCandidatResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter manuellement une matière au dossier",
)
def ajouter_matiere(
    payload: MatiereCandidatCreate,
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    return equivalence_service.ajouter_matiere_candidat(
        db=db,
        demande_id=demande.id,
        intitule=payload.intitule,
        description=payload.description,
        credits=payload.credits,
        volume_horaire=payload.volume_horaire,
        note=payload.note,
        document_id=payload.document_id,
    )


@router.delete(
    "/{demande_id}/matieres/{matiere_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une matière du dossier",
)
def supprimer_matiere(
    demande_id: int = Path(gt=0),
    matiere_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    equivalence_service.supprimer_matiere_candidat(
        db=db,
        demande_id=demande.id,
        matiere_id=matiere_id,
    )
    return None
