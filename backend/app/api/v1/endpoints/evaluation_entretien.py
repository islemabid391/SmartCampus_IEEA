"""API de l'évaluation d'entretien et du rapport de compétences (SA-80).

- Candidat : GET /me/entretiens/{id}/rapport (niveau, points forts, difficultés, synthèse).
- Responsable : GET /responsable/entretiens/{id}/evaluation (rapport complet, réponses à vérifier) ;
  ?refaire=true relance l'évaluation (par exemple après une correction de la banque).
L'évaluation est faite au premier appel, puis conservée.
"""
from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat, require_responsable
from app.models.utilisateur import Utilisateur
from app.schemas.evaluation_entretien import RapportCandidat, RapportResponsable
from app.services import evaluation_entretien_service as service
from app.services.evaluation_entretien_service import EvaluationErreur

router_candidat = APIRouter(prefix="/me/entretiens", tags=["Entretien : rapport de compétences (candidat, SA-80)"])
router_responsable = APIRouter(prefix="/responsable/entretiens",
                               tags=["Entretien : évaluation (responsable, SA-80)"])


def _http(e: EvaluationErreur) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


@router_candidat.get("/{session_id}/rapport", response_model=RapportCandidat)
def mon_rapport(session_id: int = Path(gt=0), utilisateur: Utilisateur = Depends(require_candidat),
                db: Session = Depends(get_db)):
    """Rapport de compétences d'un entretien terminé (409 tant qu'il est en cours)."""
    try:
        return service.rapport_candidat(db, utilisateur, session_id)
    except EvaluationErreur as e:
        raise _http(e) from e


@router_responsable.get("/{session_id}/evaluation", response_model=RapportResponsable)
def evaluation(session_id: int = Path(gt=0), refaire: bool = False,
               utilisateur: Utilisateur = Depends(require_responsable), db: Session = Depends(get_db)):
    """Rapport complet : scores par compétence et par critère, détail de chaque réponse, réponses à vérifier."""
    try:
        return service.rapport_responsable(db, utilisateur, session_id, refaire=refaire)
    except EvaluationErreur as e:
        raise _http(e) from e