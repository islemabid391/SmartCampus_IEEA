"""Schémas de l'évaluation d'entretien et du rapport de compétences (SA-80)."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class RapportCandidat(BaseModel):
    """Ce que reçoit le candidat : son niveau, ses points forts, ses difficultés, une synthèse."""

    session_id: int
    formation: str
    niveau: str
    score_global: Decimal | None
    points_forts: list[str]
    difficultes: list[str]
    synthese: str
    reponses_en_cours_de_verification: int
    date_evaluation: datetime


class EvaluationReponseDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ordre: int
    enonce: str
    competence: str
    difficulte: str
    type_question: str
    reponse_candidat: str | None
    methode: str
    score: Decimal
    notes_criteres: dict
    elements_trouves: list[str]
    elements_manquants: list[str]
    justification: str | None
    fiable: bool
    raison_non_fiable: str | None


class RapportResponsable(RapportCandidat):
    """Rapport complet : scores par compétence et par critère, détail et réponses à vérifier."""

    utilisateur_id: int
    scores_par_competence: dict
    scores_par_critere: dict
    nb_reponses: int
    nb_a_verifier: int
    modele: str | None
    reponses: list[EvaluationReponseDetail]
    a_verifier: list[EvaluationReponseDetail]