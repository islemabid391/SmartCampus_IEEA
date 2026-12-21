"""Schémas de la consultation publique du catalogue (SA-86)."""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class EtablissementPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    nom: str


class TarifPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    frais_scolarite: Decimal
    devise: str
    modalites_paiement: str | None = None
    valide_du: date | None = None
    valide_au: date | None = None


class ConditionPublique(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: str
    description: str | None = None
    valeur_min: Decimal | None = None
    niveau_requis: str | None = None


class SpecialitePublique(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    nom: str
    description: str | None = None


class PasserellePublique(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    formation_cible: str
    conditions: str | None = None


class FormationResume(BaseModel):
    id: int
    code: str
    nom: str
    cycle: str
    duree_annees: int
    modalites: str | None = None
    langue: str | None = None
    description: str | None = None
    etablissement: EtablissementPublic
    specialites: list[str] = []
    tarif: TarifPublic | None = None


class FormationDetail(FormationResume):
    debouches: str | None = None
    source_url: str | None = None
    programme: list[SpecialitePublique] = []
    prerequis: list[ConditionPublique] = []
    tarifs: list[TarifPublic] = []
    passerelles: list[PasserellePublique] = []
