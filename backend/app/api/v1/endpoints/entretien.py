"""API de l'entretien interactif (SA-79).

Candidat : démarrer (ou reprendre) un entretien, répondre question par question, suivre sa
progression, abandonner. Responsable : consulter les entretiens des formations de son
établissement, avec les réponses de référence (pour l'évaluation, SA-80).
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat, require_responsable
from app.models.utilisateur import Utilisateur
from app.schemas.session_entretien import DemarrerEntretien, EntretienDetail, EntretienVue, ReponseCandidat
from app.services import entretien_service as service
from app.services.entretien_service import EntretienErreur

router_candidat = APIRouter(prefix="/me/entretiens", tags=["Entretien interactif (candidat, SA-79)"])
router_responsable = APIRouter(prefix="/responsable/entretiens", tags=["Entretien interactif (responsable, SA-79)"])


def _http(e: EntretienErreur) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


# ------------------------------------------------------------------------------------------ candidat
@router_candidat.post("", response_model=EntretienVue, status_code=201)
def demarrer(data: DemarrerEntretien, response: Response, utilisateur: Utilisateur = Depends(require_candidat),
             db: Session = Depends(get_db)):
    """Démarre l'entretien et pose la première question (201), ou reprend l'entretien en cours (200)."""
    try:
        session, nouvelle = service.demarrer(db, utilisateur, data.formation_id)
    except EntretienErreur as e:
        raise _http(e) from e
    if not nouvelle:
        response.status_code = 200
    return service.vue(db, session)


@router_candidat.get("", response_model=list[EntretienVue])
def mes_entretiens(utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    try:
        return [service.vue(db, s) for s in service.lister_candidat(db, utilisateur)]
    except EntretienErreur as e:
        raise _http(e) from e


@router_candidat.get("/{session_id}", response_model=EntretienVue)
def progression(session_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
                db: Session = Depends(get_db)):
    """Progression et question courante (pour reprendre l'entretien plus tard)."""
    try:
        return service.vue(db, service.lire(db, utilisateur, session_id))
    except EntretienErreur as e:
        raise _http(e) from e


@router_candidat.post("/{session_id}/reponses", response_model=EntretienVue)
def repondre(data: ReponseCandidat, session_id: int = Path(gt=0),
             utilisateur: Utilisateur = Depends(require_candidat), db: Session = Depends(get_db)):
    """Répond à la question courante ; renvoie la question suivante, ou l'entretien terminé."""
    try:
        return service.vue(db, service.repondre(db, utilisateur, session_id, data))
    except EntretienErreur as e:
        raise _http(e) from e


@router_candidat.post("/{session_id}/abandonner", response_model=EntretienVue)
def abandonner(session_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
               db: Session = Depends(get_db)):
    try:
        return service.vue(db, service.abandonner(db, utilisateur, session_id))
    except EntretienErreur as e:
        raise _http(e) from e


# ------------------------------------------------------------------------------------------ responsable
@router_responsable.get("", response_model=list[EntretienVue])
def entretiens(formation_id: int | None = Query(default=None, gt=0),
               statut: Literal["en_cours", "terminee", "abandonnee"] | None = None,
               utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    try:
        return [service.vue(db, s) for s in service.lister_responsable(db, utilisateur, formation_id, statut)]
    except EntretienErreur as e:
        raise _http(e) from e


@router_responsable.get("/{session_id}", response_model=EntretienDetail)
def detail(session_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
           db: Session = Depends(get_db)):
    """Toutes les questions posées, les réponses du candidat et les références."""
    try:
        return service.detail_responsable(db, utilisateur, session_id)
    except EntretienErreur as e:
        raise _http(e) from e