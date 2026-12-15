"""API de préinscription du candidat : brouillon, modification, soumission (SA-74)."""
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat
from app.models.utilisateur import Utilisateur
from app.schemas.preinscription import (
    InformationsCandidat, PreinscriptionCreate, PreinscriptionResponse, PreinscriptionUpdate, SoumissionRequest,
)
from app.services import preinscription_service as service
from app.services.preinscription_confirmation_service import PreinscriptionErreur

router = APIRouter(prefix="/me/preinscriptions", tags=["Préinscriptions (SA-74)"])


def _http(erreur: PreinscriptionErreur) -> HTTPException:
    detail = {"message": erreur.message, "champs_manquants": erreur.champs} \
        if isinstance(erreur, service.ChampsManquantsErreur) else erreur.message
    return HTTPException(status_code=erreur.status_code, detail=detail)


@router.post("", response_model=PreinscriptionResponse, status_code=201)
def creer(data: PreinscriptionCreate, utilisateur: Utilisateur = Depends(require_candidat),
          db: Session = Depends(get_db)):
    """Enregistre la formation choisie et les informations déjà connues, en brouillon."""
    try:
        infos = InformationsCandidat(**data.model_dump(exclude={"formation_id"}, exclude_unset=True))
        return service.vue(db, service.creer_brouillon(db, utilisateur, data.formation_id, infos))
    except PreinscriptionErreur as e:
        raise _http(e) from e


@router.get("", response_model=list[PreinscriptionResponse])
def lister(utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    try:
        return [service.vue(db, p) for p in service.lister(db, utilisateur)]
    except PreinscriptionErreur as e:
        raise _http(e) from e


@router.get("/{preinscription_id}", response_model=PreinscriptionResponse)
def lire(preinscription_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
         db: Session = Depends(get_db)):
    try:
        return service.vue(db, service.obtenir(db, utilisateur, preinscription_id))
    except PreinscriptionErreur as e:
        raise _http(e) from e


@router.put("/{preinscription_id}", response_model=PreinscriptionResponse)
def modifier(data: PreinscriptionUpdate, preinscription_id: int = Path(gt=0),
             utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    """Sauvegarde le brouillon (mise à jour partielle : seuls les champs envoyés changent)."""
    try:
        return service.vue(db, service.modifier_brouillon(db, utilisateur, preinscription_id, data))
    except PreinscriptionErreur as e:
        raise _http(e) from e


@router.post("/{preinscription_id}/soumettre", response_model=PreinscriptionResponse)
def soumettre(data: SoumissionRequest, preinscription_id: int = Path(gt=0),
              utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    """Soumet la demande : vérifie les champs obligatoires et enregistre le consentement."""
    try:
        return service.vue(db, service.soumettre(db, utilisateur, preinscription_id, data.consentement))
    except PreinscriptionErreur as e:
        raise _http(e) from e


@router.delete("/{preinscription_id}", status_code=204)
def supprimer(preinscription_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
              db: Session = Depends(get_db)):
    """Abandonne un brouillon (une demande soumise ne peut pas être supprimée)."""
    try:
        service.supprimer_brouillon(db, utilisateur, preinscription_id)
    except PreinscriptionErreur as e:
        raise _http(e) from e
    return Response(status_code=204)
