"""Veille des sites officiels (architecture révision 3, §12.5) : routes du Dashboard responsable.

- GET  /api/v1/agent/veille         : état de chaque page officielle surveillée ;
- POST /api/v1/agent/veille/lancer  : lancer un passage de veille maintenant.
Les écarts de tarifs sont signalés (journal `veille_divergence`), jamais appliqués automatiquement.
"""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.models.utilisateur import Utilisateur
from app.models.veille import VeillePage
from app.services.veille_service import lancer_veille

router = APIRouter(prefix="/agent/veille", tags=["Agent IA - veille des sites officiels"])


class PageVeille(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    url: str
    statut: str
    montants: list[str]
    echecs_consecutifs: int
    derniere_verification: datetime
    dernier_changement: datetime | None


class BilanVeilleResponse(BaseModel):
    pages: int
    inchangees: int
    modifiees: int
    nouvelles: int
    inaccessibles: int
    divergences: list[dict]
    alertes: list[str]


@router.get("", response_model=list[PageVeille], summary="État des pages officielles surveillées")
def lire_veille(db: Session = Depends(get_db), _: Utilisateur = Depends(require_responsable)):
    return db.scalars(select(VeillePage).order_by(VeillePage.url)).all()


@router.post("/lancer", response_model=BilanVeilleResponse, summary="Lancer la veille maintenant")
def lancer(db: Session = Depends(get_db), _: Utilisateur = Depends(require_responsable)):
    return lancer_veille(db).__dict__