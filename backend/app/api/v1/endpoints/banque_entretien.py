"""API de la banque de questions et des critères de l'entretien (SA-78) : Dashboard responsable.

Toutes les routes sont réservées au responsable, pour les formations de son établissement.
Les réponses de référence n'apparaissent que dans ces routes, jamais côté candidat.
"""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.models.utilisateur import Utilisateur
from app.schemas.entretien import (
    CritereCreate,
    CritereResponse,
    CritereUpdate,
    Difficulte,
    QuestionCreate,
    QuestionResponse,
    QuestionUpdate,
    ResumeBanque,
)
from app.services import banque_entretien_service as service
from app.services.banque_entretien_service import BanqueErreur

router = APIRouter(prefix="/responsable/entretien",
                   tags=["Entretien : banque de questions (responsable, SA-78)"])


def _http(e: BanqueErreur) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


# ------------------------------------------------------------------------------------------ questions
@router.get("/formations/{formation_id}/questions", response_model=list[QuestionResponse])
def lister_questions(formation_id: int = Path(gt=0), difficulte: Difficulte | None = None,
                     competence: str | None = Query(default=None, max_length=100),
                     inclure_inactives: bool = False,
                     utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    """Questions de la formation (filtres : difficulté, compétence)."""
    try:
        return service.lister_questions(db, utilisateur, formation_id, difficulte, competence, inclure_inactives)
    except BanqueErreur as e:
        raise _http(e) from e


@router.post("/formations/{formation_id}/questions", response_model=QuestionResponse, status_code=201)
def creer_question(data: QuestionCreate, formation_id: int = Path(gt=0),
                   utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    """Ajoute une question (ouverte ou à choix multiple) avec sa réponse de référence."""
    try:
        return service.creer_question(db, utilisateur, formation_id, data)
    except BanqueErreur as e:
        raise _http(e) from e


@router.get("/questions/{question_id}", response_model=QuestionResponse)
def lire_question(question_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
                  db: Session = Depends(get_db)):
    try:
        return service.lire_question(db, utilisateur, question_id)
    except BanqueErreur as e:
        raise _http(e) from e


@router.patch("/questions/{question_id}", response_model=QuestionResponse)
def modifier_question(data: QuestionUpdate, question_id: int = Path(gt=0),
                      utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    """Modifie seulement les champs envoyés ; la question est revalidée en entier (422 si incohérente)."""
    try:
        return service.modifier_question(db, utilisateur, question_id, data)
    except BanqueErreur as e:
        raise _http(e) from e


@router.delete("/questions/{question_id}", status_code=204)
def desactiver_question(question_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
                        db: Session = Depends(get_db)):
    """Désactive la question (jamais supprimée : les entretiens passés la citent)."""
    try:
        service.desactiver_question(db, utilisateur, question_id)
    except BanqueErreur as e:
        raise _http(e) from e
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------ critères
@router.get("/formations/{formation_id}/criteres", response_model=list[CritereResponse])
def lister_criteres(formation_id: int = Path(gt=0), inclure_inactifs: bool = False,
                    utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    try:
        return service.lister_criteres(db, utilisateur, formation_id, inclure_inactifs)
    except BanqueErreur as e:
        raise _http(e) from e


@router.post("/formations/{formation_id}/criteres", response_model=CritereResponse, status_code=201)
def creer_critere(data: CritereCreate, formation_id: int = Path(gt=0),
                  utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    """Ajoute un critère de notation pondéré (409 si le nom existe déjà pour cette formation)."""
    try:
        return service.creer_critere(db, utilisateur, formation_id, data)
    except BanqueErreur as e:
        raise _http(e) from e


@router.patch("/criteres/{critere_id}", response_model=CritereResponse)
def modifier_critere(data: CritereUpdate, critere_id: int = Path(gt=0),
                     utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    try:
        return service.modifier_critere(db, utilisateur, critere_id, data)
    except BanqueErreur as e:
        raise _http(e) from e


@router.delete("/criteres/{critere_id}", status_code=204)
def desactiver_critere(critere_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
                       db: Session = Depends(get_db)):
    try:
        service.desactiver_critere(db, utilisateur, critere_id)
    except BanqueErreur as e:
        raise _http(e) from e
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------ état
@router.get("/formations/{formation_id}/resume", response_model=ResumeBanque)
def resume(formation_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_responsable),
           db: Session = Depends(get_db)):
    """Nombre de questions par difficulté et compétence, poids des critères, banque prête ou non."""
    try:
        return service.resume_banque(db, utilisateur, formation_id)
    except BanqueErreur as e:
        raise _http(e) from e