"""API de gestion des rendez-vous : créneaux, réservation, confirmation (SA-75)."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat, require_responsable
from app.models.utilisateur import Utilisateur
from app.schemas.rendez_vous import CreneauCreate, CreneauResponse, RendezVousResponse, ReservationRequest
from app.services import rendez_vous_service as service
from app.services.rendez_vous_service import RendezVousErreur

router_candidat = APIRouter(prefix="/me/rendez-vous", tags=["Rendez-vous (candidat, SA-75)"])
router_responsable = APIRouter(prefix="/responsable", tags=["Rendez-vous (responsable, SA-75)"])


def _http(e: RendezVousErreur) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


# ------------------------------------------------------------------------------------------ candidat
@router_candidat.get("/creneaux", response_model=list[CreneauResponse])
def creneaux_disponibles(preinscription_id: int = Query(gt=0), du: datetime | None = None,
                         au: datetime | None = None, utilisateur: Utilisateur = Depends(require_candidat),
                         db: Session = Depends(get_db)):
    """Créneaux libres des responsables de l'établissement de la formation choisie."""
    try:
        return service.creneaux_disponibles(db, utilisateur, preinscription_id, du, au)
    except RendezVousErreur as e:
        raise _http(e) from e


@router_candidat.post("", response_model=RendezVousResponse, status_code=201)
def reserver(data: ReservationRequest, utilisateur: Utilisateur = Depends(require_candidat),
             db: Session = Depends(get_db)):
    """Réserve un créneau (409 s'il est déjà pris). Le rendez-vous reste « propose » jusqu'à confirmation."""
    try:
        return service.vue(db, service.reserver(db, utilisateur, data.preinscription_id, data.creneau_id))
    except RendezVousErreur as e:
        raise _http(e) from e


@router_candidat.get("", response_model=list[RendezVousResponse])
def mes_rendez_vous(utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    try:
        return [service.vue(db, r) for r in service.lister_candidat(db, utilisateur)]
    except RendezVousErreur as e:
        raise _http(e) from e


@router_candidat.post("/{rendez_vous_id}/annuler", response_model=RendezVousResponse)
def annuler_candidat(rendez_vous_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
                     db: Session = Depends(get_db)):
    try:
        return service.vue(db, service.annuler(db, utilisateur, rendez_vous_id))
    except RendezVousErreur as e:
        raise _http(e) from e


# ------------------------------------------------------------------------------------------ responsable
@router_responsable.post("/creneaux", response_model=CreneauResponse, status_code=201)
def creer_creneau(data: CreneauCreate, utilisateur: Utilisateur = Depends(require_responsable),
                  db: Session = Depends(get_db)):
    """Enregistre un créneau disponible."""
    try:
        return service._vue_creneau(service.creer_creneau(db, utilisateur, data), False)
    except RendezVousErreur as e:
        raise _http(e) from e


@router_responsable.get("/creneaux", response_model=list[CreneauResponse])
def mes_creneaux(a_venir: bool = True, utilisateur: Utilisateur = Depends(require_responsable),
                 db: Session = Depends(get_db)):
    try:
        return service.lister_creneaux_responsable(db, utilisateur, a_venir)
    except RendezVousErreur as e:
        raise _http(e) from e


@router_responsable.delete("/creneaux/{creneau_id}", status_code=204)
def supprimer_creneau(creneau_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
                      db: Session = Depends(get_db)):
    try:
        service.supprimer_creneau(db, utilisateur, creneau_id)
    except RendezVousErreur as e:
        raise _http(e) from e
    return Response(status_code=204)


@router_responsable.get("/rendez-vous", response_model=list[RendezVousResponse])
def rendez_vous_recus(statut: str | None = Query(default=None, pattern="^(propose|confirme|annule|realise)$"),
                      utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    try:
        return [service.vue(db, r) for r in service.lister_responsable(db, utilisateur, statut)]
    except RendezVousErreur as e:
        raise _http(e) from e


@router_responsable.post("/rendez-vous/{rendez_vous_id}/confirmer", response_model=RendezVousResponse)
def confirmer(rendez_vous_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
              db: Session = Depends(get_db)):
    try:
        return service.vue(db, service.confirmer(db, utilisateur, rendez_vous_id))
    except RendezVousErreur as e:
        raise _http(e) from e


@router_responsable.post("/rendez-vous/{rendez_vous_id}/annuler", response_model=RendezVousResponse)
def annuler_responsable(rendez_vous_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
                        db: Session = Depends(get_db)):
    try:
        return service.vue(db, service.annuler(db, utilisateur, rendez_vous_id))
    except RendezVousErreur as e:
        raise _http(e) from e
