"""Évaluation d'un entretien et rapport de compétences (SA-80, story SA-77).

- `evaluation_entretien` : une évaluation par entretien terminé (score global, niveau,
  scores par compétence et par critère, points forts, difficultés, synthèse) ;
- `evaluation_reponse` : le détail pour chaque réponse (notes par critère, éléments attendus
  trouvés ou manquants, justification) et, surtout, si l'évaluation est FIABLE. Une réponse
  impossible à évaluer de façon fiable est signalée avec sa raison, exclue du score, et doit
  être vérifiée par un responsable.
"""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base

TZ = DateTime(timezone=True)
NIVEAUX = ("insuffisant", "passable", "bon", "excellent", "indetermine")


class EvaluationEntretien(Base):
    __tablename__ = "evaluation_entretien"
    __table_args__ = (
        CheckConstraint("niveau IN ('insuffisant','passable','bon','excellent','indetermine')", name="niveau"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("session_entretien.id", ondelete="CASCADE"), unique=True)
    score_global: Mapped[float | None] = mapped_column(Numeric(5, 2))     # sur 100, réponses fiables seulement
    niveau: Mapped[str] = mapped_column(String(20))
    scores_par_competence: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    scores_par_critere: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    points_forts: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    difficultes: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    synthese: Mapped[str] = mapped_column(Text)
    nb_reponses: Mapped[int] = mapped_column(Integer)
    nb_a_verifier: Mapped[int] = mapped_column(Integer)                   # réponses non fiables
    modele: Mapped[str | None] = mapped_column(String(100))               # LLM utilisé, s'il y en a un
    date_evaluation: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class EvaluationReponse(Base):
    __tablename__ = "evaluation_reponse"
    __table_args__ = (
        CheckConstraint("methode IN ('qcm','criteres_llm','elements_attendus')", name="methode"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    evaluation_id: Mapped[int] = mapped_column(ForeignKey("evaluation_entretien.id", ondelete="CASCADE"),
                                               index=True)
    reponse_id: Mapped[int] = mapped_column(ForeignKey("reponse_entretien.id", ondelete="CASCADE"), unique=True)
    methode: Mapped[str] = mapped_column(String(20))
    score: Mapped[float] = mapped_column(Numeric(5, 4))                   # 0 à 1
    notes_criteres: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    elements_trouves: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    elements_manquants: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    justification: Mapped[str | None] = mapped_column(Text)
    fiable: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    raison_non_fiable: Mapped[str | None] = mapped_column(Text)