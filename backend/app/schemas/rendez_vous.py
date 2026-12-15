"""Schémas de la gestion des rendez-vous (SA-75)."""
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DUREE_MIN = timedelta(minutes=10)
DUREE_MAX = timedelta(hours=4)


def _aware(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("La date doit contenir un fuseau horaire (ex. 2026-12-20T10:00:00+01:00).")
    return v.astimezone(timezone.utc)


class CreneauCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    debut: datetime
    fin: datetime
    lieu_ou_lien: str | None = Field(default=None, max_length=255)

    _fuseau = field_validator("debut", "fin")(_aware)

    @field_validator("lieu_ou_lien")
    @classmethod
    def _nettoyer(cls, v):
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _duree(self):
        if self.fin <= self.debut:
            raise ValueError("La fin doit être postérieure au début.")
        duree = self.fin - self.debut
        if duree < DUREE_MIN or duree > DUREE_MAX:
            raise ValueError("Un créneau dure entre 10 minutes et 4 heures.")
        return self


class CreneauResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    responsable_id: int
    debut: datetime
    fin: datetime
    lieu_ou_lien: str | None = None
    reserve: bool = False


class ReservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preinscription_id: int = Field(gt=0)
    creneau_id: int = Field(gt=0)


class RendezVousResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    preinscription_id: int
    creneau_id: int | None = None
    responsable_id: int
    responsable_nom: str | None = None
    candidat_nom: str | None = None
    formation_nom: str | None = None
    date_heure: datetime
    fin: datetime | None = None
    statut: str
    lieu_ou_lien: str | None = None
