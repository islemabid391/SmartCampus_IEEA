from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.schemas.synchronisation import EtatSynchronisation, TacheResponse
from app.services.sync_worker import worker
from app.services.synchronisation_service import (
    RelanceImpossible, compter_par_statut, lister_taches, relancer_echecs, relancer_tache)

router = APIRouter(prefix="/synchronisation", tags=["Synchronisation (SA-49)"],
                   dependencies=[Depends(require_responsable)])


@router.get("/etat", response_model=EtatSynchronisation)
def etat(db: Session = Depends(get_db)):
    """Nombre de tâches par statut et état du traitement automatique."""
    return EtatSynchronisation(worker_actif=worker.actif, **compter_par_statut(db))


@router.get("/taches", response_model=list[TacheResponse])
def taches(statut: Literal["en_attente", "en_cours", "termine", "echec"] | None = None,
           limite: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    """Suivi de chaque traitement (plus récents d'abord)."""
    return lister_taches(db, statut, limite)


@router.post("/taches/{tache_id}/relancer", response_model=TacheResponse)
def relancer(tache_id: int, db: Session = Depends(get_db)):
    """Relance une tâche échouée (SA-50) : elle repasse « en_attente », sans créer de doublon."""
    try:
        return relancer_tache(db, tache_id)
    except RelanceImpossible as exc:
        raise HTTPException(404 if "introuvable" in str(exc) else 409, str(exc))


@router.post("/relancer-echecs", response_model=list[TacheResponse])
def relancer_tout(db: Session = Depends(get_db)):
    """Relance toutes les tâches échouées."""
    return relancer_echecs(db)
