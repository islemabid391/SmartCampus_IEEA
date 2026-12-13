"""Configuration de l'agent IA (SA-67) : outils métier et sources autorisés.

Routes réservées aux responsables, prévues pour le Dashboard responsable :
- GET  : voir les outils prédéfinis et les sources, et ce qui est autorisé ;
- PUT  : choisir les outils et les sources autorisés (liste complète, remplace la précédente) ;
- POST /reinitialiser : tout réautoriser.
La modification s'applique au message suivant de chaque conversation et est journalisée.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.models.utilisateur import Utilisateur
from app.services.configuration_agent_service import (
    ConfigurationInvalide,
    decrire,
    lire_configuration,
    modifier_configuration,
    reinitialiser_configuration,
)

router = APIRouter(prefix="/agent/configuration", tags=["Agent IA - configuration"])


class OutilConfiguration(BaseModel):
    nom: str
    description: str
    niveau: int
    workflows: list[str]
    source: str | None
    autorise: bool
    actif: bool = Field(description="Faux si l'outil est autorisé mais que sa source est désactivée")


class SourceConfiguration(BaseModel):
    code: str
    libelle: str
    autorisee: bool


class ConfigurationResponse(BaseModel):
    outils: list[OutilConfiguration]
    sources: list[SourceConfiguration]
    personnalisee: bool = Field(description="Faux : configuration d'origine (tout est autorisé)")
    date_maj: datetime | None
    maj_par_id: int | None


class ConfigurationUpdate(BaseModel):
    outils_autorises: list[str] = Field(max_length=50, examples=[[
        "lister_formations", "consulter_formation", "consulter_conditions_admission",
        "recommander_formations", "lire_etat_dossier"]])
    sources_autorisees: list[str] = Field(max_length=50, examples=[[
        "catalogue_officiel", "documents_brochure", "documents_faq", "documents_reglement"]])


@router.get("", response_model=ConfigurationResponse, summary="Voir les outils et sources de l'agent")
def lire(db: Session = Depends(get_db), _: Utilisateur = Depends(require_responsable)):
    return decrire(lire_configuration(db))


@router.put("", response_model=ConfigurationResponse, summary="Choisir les outils et sources autorisés")
def modifier(
    data: ConfigurationUpdate,
    db: Session = Depends(get_db),
    utilisateur: Utilisateur = Depends(require_responsable),
):
    try:
        configuration = modifier_configuration(db, utilisateur, data.outils_autorises, data.sources_autorisees)
    except ConfigurationInvalide as erreur:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(erreur))
    return decrire(configuration)


@router.post("/reinitialiser", response_model=ConfigurationResponse,
             summary="Réautoriser tous les outils et toutes les sources")
def reinitialiser(db: Session = Depends(get_db), utilisateur: Utilisateur = Depends(require_responsable)):
    return decrire(reinitialiser_configuration(db, utilisateur))