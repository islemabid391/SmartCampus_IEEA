
"""Routes sécurisées de confirmation de préinscription (SA-63)."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat
from app.models.utilisateur import Utilisateur
from app.services.preinscription_confirmation_service import (
    PreinscriptionErreur,
    annuler_confirmation,
    confirmer_preinscription,
    demander_confirmation,
)


router = APIRouter(
    prefix="/me/conversations",
    tags=["Préinscriptions"],
)


class DemandePreinscriptionRequest(BaseModel):
    formation_id: int = Field(gt=0)


class ConfirmationPreinscriptionRequest(BaseModel):
    token: str = Field(min_length=20, max_length=256)
    consentement: Literal[True]


class AnnulationPreinscriptionRequest(BaseModel):
    token: str = Field(min_length=20, max_length=256)


@router.post("/{conversation_id}/preinscriptions/demander")
def demander_preinscription(
    data: DemandePreinscriptionRequest,
    conversation_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    try:
        return demander_confirmation(
            db=db,
            utilisateur=utilisateur,
            conversation_id=conversation_id,
            formation_id=data.formation_id,
        )
    except PreinscriptionErreur as erreur:
        raise HTTPException(
            status_code=erreur.status_code,
            detail=erreur.message,
        ) from erreur


@router.post("/{conversation_id}/preinscriptions/confirmer")
def confirmer_demande_preinscription(
    data: ConfirmationPreinscriptionRequest,
    conversation_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    try:
        return confirmer_preinscription(
            db=db,
            utilisateur=utilisateur,
            conversation_id=conversation_id,
            token=data.token,
            consentement=data.consentement,
        )
    except PreinscriptionErreur as erreur:
        raise HTTPException(
            status_code=erreur.status_code,
            detail=erreur.message,
        ) from erreur


@router.post("/{conversation_id}/preinscriptions/annuler")
def annuler_demande_preinscription(
    payload: AnnulationPreinscriptionRequest,
    conversation_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    try:
        return annuler_confirmation(
            db=db,
            utilisateur=utilisateur,
            conversation_id=conversation_id,
            token=payload.token,
        )
    except PreinscriptionErreur as erreur:
        raise HTTPException(
            status_code=erreur.status_code,
            detail=erreur.message,
        ) from erreur
