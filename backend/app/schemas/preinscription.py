"""Schémas des préinscriptions (SA-74)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

NIVEAUX = ("bac", "bac+1", "bac+2", "licence", "master", "autre")
Niveau = Literal["bac", "bac+1", "bac+2", "licence", "master", "autre"]
ANNEE_MIN = 1980


def _nettoyer(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


class InformationsCandidat(BaseModel):
    """Champs modifiables d'un brouillon ; tous facultatifs tant que la demande n'est pas soumise."""
    model_config = ConfigDict(extra="forbid")

    telephone: str | None = Field(default=None, max_length=30)
    date_naissance: date | None = None
    nationalite: str | None = Field(default=None, max_length=80)
    ville: str | None = Field(default=None, max_length=100)
    niveau_etudes: Niveau | None = None
    diplome_obtenu: str | None = Field(default=None, max_length=200)
    etablissement_origine: str | None = Field(default=None, max_length=200)
    annee_obtention: int | None = None
    moyenne: Decimal | None = Field(default=None, ge=0, le=20, max_digits=4, decimal_places=2)
    motivation: str | None = Field(default=None, max_length=2000)

    @field_validator("telephone", "nationalite", "ville", "diplome_obtenu", "etablissement_origine", "motivation")
    @classmethod
    def _espaces(cls, v):
        return _nettoyer(v)

    @field_validator("telephone")
    @classmethod
    def _telephone(cls, v):
        if v is not None and not (7 <= sum(c.isdigit() for c in v) <= 15 and all(c.isdigit() or c in "+ .-()" for c in v)):
            raise ValueError("Numéro de téléphone invalide.")
        return v

    @field_validator("date_naissance")
    @classmethod
    def _naissance(cls, v):
        if v is not None:
            age = (date.today() - v).days / 365.25
            if not 14 <= age <= 80:
                raise ValueError("Date de naissance invraisemblable (âge entre 14 et 80 ans).")
        return v

    @field_validator("annee_obtention")
    @classmethod
    def _annee(cls, v):
        if v is not None and not ANNEE_MIN <= v <= date.today().year + 1:
            raise ValueError(f"Année d'obtention entre {ANNEE_MIN} et {date.today().year + 1}.")
        return v


class PreinscriptionCreate(InformationsCandidat):
    formation_id: int = Field(gt=0)


class PreinscriptionUpdate(InformationsCandidat):
    """Mise à jour partielle : seuls les champs envoyés sont modifiés (null efface un champ)."""


class SoumissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consentement: Literal[True]


class PreinscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    formation_id: int
    formation_nom: str | None = None
    statut: str
    consentement: bool
    telephone: str | None
    date_naissance: date | None
    nationalite: str | None
    ville: str | None
    niveau_etudes: str | None
    diplome_obtenu: str | None
    etablissement_origine: str | None
    annee_obtention: int | None
    moyenne: Decimal | None
    motivation: str | None
    champs_manquants: list[str] = []
    date_creation: datetime
    date_modification: datetime | None
    date_soumission: datetime | None
