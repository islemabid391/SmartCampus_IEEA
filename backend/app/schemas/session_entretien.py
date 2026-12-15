"""Schémas de l'entretien interactif (SA-79).

Côté candidat, une question posée ne contient JAMAIS la réponse de référence, les éléments
attendus ni la bonne option : seul le responsable les voit (détail d'un entretien).
"""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DemarrerEntretien(BaseModel):
    model_config = ConfigDict(extra="forbid")
    formation_id: int = Field(gt=0)


class ReponseCandidat(BaseModel):
    """Réponse à la question courante : un texte (question ouverte) OU une option (choix multiple)."""

    model_config = ConfigDict(extra="forbid")
    reponse_texte: str | None = Field(default=None, max_length=4000)
    reponse_option: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _une_seule_forme(self):
        texte = (self.reponse_texte or "").strip()
        self.reponse_texte = texte or None
        if (self.reponse_texte is None) == (self.reponse_option is None):
            raise ValueError("Donnez soit un texte (question ouverte), soit le numéro d'une option.")
        return self


class QuestionPosee(BaseModel):
    """Ce que voit le candidat."""

    ordre: int
    enonce: str
    type_question: str
    options: list[str] | None
    competence: str
    difficulte: str


class EntretienVue(BaseModel):
    id: int
    formation_id: int
    formation: str
    statut: str
    nb_questions_prevues: int
    questions_posees: int
    questions_repondues: int
    progression: int = Field(description="Pourcentage de questions répondues.")
    question_courante: QuestionPosee | None
    date_debut: datetime
    date_derniere_activite: datetime
    date_fin: datetime | None


class ReponseDetail(BaseModel):
    """Vue responsable d'une question posée, avec la référence (utilisée par l'évaluation, SA-80)."""

    model_config = ConfigDict(from_attributes=True)

    ordre: int
    origine: str
    question_id: int | None
    enonce: str
    type_question: str
    options: list[str] | None
    bonne_option: int | None
    reponse_reference: str
    elements_attendus: list[str]
    competence: str
    difficulte: str
    points: Decimal
    reponse_texte: str | None
    reponse_option: int | None
    date_pose: datetime
    date_reponse: datetime | None


class EntretienDetail(EntretienVue):
    utilisateur_id: int
    reponses: list[ReponseDetail]