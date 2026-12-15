"""Schémas de la banque de questions et des critères de l'entretien (SA-78)."""
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TypeQuestion = Literal["ouverte", "choix_multiple"]
Difficulte = Literal["facile", "moyen", "difficile"]


def _texte(v: str | None) -> str | None:
    return None if v is None else " ".join(v.split())


class QuestionCreate(BaseModel):
    """Une question de la banque. Les réponses de référence ne sont jamais montrées au candidat."""

    model_config = ConfigDict(extra="forbid")

    enonce: str = Field(min_length=10, max_length=2000)
    type_question: TypeQuestion = "ouverte"
    reponse_reference: str = Field(min_length=2, max_length=4000,
                                   description="Réponse attendue (ou justification de la bonne option).")
    elements_attendus: list[str] = Field(default_factory=list, max_length=15,
                                         description="Idées ou mots-clés attendus dans une bonne réponse.")
    options: list[str] | None = Field(default=None, description="Choix proposés (question à choix multiple).")
    bonne_option: int | None = Field(default=None, ge=0, description="Indice (à partir de 0) de la bonne option.")
    competence: str = Field(min_length=2, max_length=100, description="Ex. : algorithmique, motivation.")
    difficulte: Difficulte
    points: Decimal = Field(default=Decimal("1"), gt=0, le=20, max_digits=5, decimal_places=2)

    @field_validator("enonce", "reponse_reference")
    @classmethod
    def _nettoyer(cls, v: str) -> str:
        return _texte(v)

    @field_validator("competence")
    @classmethod
    def _competence(cls, v: str) -> str:
        return _texte(v).lower()

    @field_validator("elements_attendus")
    @classmethod
    def _elements(cls, v: list[str]) -> list[str]:
        propres = [_texte(e) for e in v if e and e.strip()]
        if any(len(e) > 150 for e in propres):
            raise ValueError("Un élément attendu fait au plus 150 caractères.")
        if len({e.lower() for e in propres}) != len(propres):
            raise ValueError("Les éléments attendus doivent être différents.")
        return propres

    @model_validator(mode="after")
    def _coherence(self):
        if self.type_question == "ouverte":
            if self.options is not None or self.bonne_option is not None:
                raise ValueError("Une question ouverte n'a ni options ni bonne option.")
            return self
        options = [_texte(o) for o in (self.options or [])]
        if not 2 <= len(options) <= 6 or any(not o for o in options):
            raise ValueError("Une question à choix multiple a entre 2 et 6 options non vides.")
        if len({o.lower() for o in options}) != len(options):
            raise ValueError("Les options doivent être différentes.")
        if self.bonne_option is None or self.bonne_option >= len(options):
            raise ValueError("La bonne option doit désigner une des options (indice à partir de 0).")
        self.options = options
        return self


class QuestionUpdate(BaseModel):
    """Modification partielle : seuls les champs envoyés changent ; la question est revalidée en entier."""

    model_config = ConfigDict(extra="forbid")

    enonce: str | None = None
    type_question: TypeQuestion | None = None
    reponse_reference: str | None = None
    elements_attendus: list[str] | None = None
    options: list[str] | None = None
    bonne_option: int | None = None
    competence: str | None = None
    difficulte: Difficulte | None = None
    points: Decimal | None = None
    actif: bool | None = None


class QuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    formation_id: int
    enonce: str
    type_question: str
    reponse_reference: str
    elements_attendus: list[str]
    options: list[str] | None
    bonne_option: int | None
    competence: str
    difficulte: str
    points: Decimal
    actif: bool
    created_at: datetime
    updated_at: datetime


class CritereCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nom: str = Field(min_length=2, max_length=100, description="Ex. : Exactitude, Clarté, Motivation.")
    description: str = Field(min_length=5, max_length=1000, description="Ce que l'évaluateur regarde.")
    poids: Decimal = Field(gt=0, le=100, max_digits=5, decimal_places=2,
                           description="Poids en % ; la somme des critères actifs doit faire 100.")
    note_max: int = Field(default=5, ge=1, le=20, description="Échelle de notation : de 0 à note_max.")

    @field_validator("nom", "description")
    @classmethod
    def _nettoyer(cls, v: str) -> str:
        return _texte(v)


class CritereUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nom: str | None = None
    description: str | None = None
    poids: Decimal | None = None
    note_max: int | None = None
    actif: bool | None = None


class CritereResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    formation_id: int
    nom: str
    description: str
    poids: Decimal
    note_max: int
    actif: bool
    created_at: datetime
    updated_at: datetime


class ResumeBanque(BaseModel):
    """État de la banque d'une formation : est-elle prête pour un entretien (SA-79) ?"""

    formation_id: int
    questions_actives: int
    par_difficulte: dict[str, int]
    par_competence: dict[str, int]
    criteres_actifs: int
    poids_total: Decimal
    prete: bool
    problemes: list[str]