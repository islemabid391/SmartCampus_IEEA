"""Confirmation des démarches préparées par l'agent (SA-76)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat
from app.models.utilisateur import Utilisateur
from app.services import action_agent_service as service
from app.services.action_agent_service import ActionErreur

router = APIRouter(prefix="/me/actions", tags=["Démarches accompagnées par l'agent (SA-76)"])


class ConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consentement: Literal[True]


def _http(e: ActionErreur) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


@router.get("/{action_id}")
def lire(action_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
         db: Session = Depends(get_db)):
    """État et récapitulatif d'une démarche préparée."""
    try:
        return service.lire(db, utilisateur, action_id)
    except ActionErreur as e:
        raise _http(e) from e


@router.post("/{action_id}/confirmer")
def confirmer(data: ConfirmationRequest, action_id: int = Path(gt=0),
              utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    """Confirme explicitement la démarche : c'est ici, et seulement ici, que le dossier est modifié."""
    try:
        return service.confirmer(db, utilisateur, action_id, data.consentement)
    except ActionErreur as e:
        raise _http(e) from e


@router.post("/{action_id}/annuler")
def annuler(action_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
            db: Session = Depends(get_db)):
    try:
        return service.annuler(db, utilisateur, action_id)
    except ActionErreur as e:
        raise _http(e) from e
