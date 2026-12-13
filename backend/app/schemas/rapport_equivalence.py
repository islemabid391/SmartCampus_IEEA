"""Schémas Pydantic pour le rapport d'équivalence et la décision humaine (SA-72)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MENTION_INDICATIVE = "estimation indicative, non officielle"


class DecisionEquivalenceRequest(BaseModel):
    decision: Literal["valide", "refuse"]
    commentaire: str | None = Field(default=None, max_length=2000)


class CorrespondanceEquivalenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rapport_id: int
    matiere_officielle_id: int
    matiere_candidat_id: int | None
    score_contenu: Decimal | None
    score_credits: Decimal | None
    score_volume: Decimal | None
    score_global: Decimal
    statut: str
    justification: str | None


class RapportEquivalenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demande_id: int
    version: int
    formation_cible_id: int
    taux_indicatif: Decimal
    methode: str
    avertissements: list[str] = Field(default_factory=list)
    statut: str
    decide_par_id: int | None
    date_decision: datetime | None
    commentaire_decision: str | None
    date_generation: datetime
    mention_legale: str = MENTION_INDICATIVE
    correspondances: list[CorrespondanceEquivalenceResponse] = Field(default_factory=list)


class RapportSommaireResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demande_id: int
    version: int
    formation_cible_id: int
    taux_indicatif: Decimal
    statut: str
    date_generation: datetime
    mention_legale: str = MENTION_INDICATIVE
