"""Entretien intelligent en cours (SA-79, story SA-77) : progression et réponses du candidat.

- `session_entretien` : un entretien d'un candidat pour une formation (en cours, terminé, abandonné),
  avec sa progression (questions posées / prévues, difficulté courante).
- `reponse_entretien` : chaque question posée, dans l'ordre, avec une COPIE de la question au moment
  où elle a été posée (énoncé, options, référence…) et la réponse du candidat. La copie garde
  l'historique exact même si la banque change ensuite, et sert à l'évaluation (SA-80).
"""
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base

TZ = DateTime(timezone=True)


class SessionEntretien(Base):
    __tablename__ = "session_entretien"
    __table_args__ = (
        CheckConstraint("statut IN ('en_cours','terminee','abandonnee')", name="statut"),
        CheckConstraint("nb_questions_prevues BETWEEN 1 AND 30", name="nb_questions_prevues"),
        # Un seul entretien en cours par candidat et par formation.
        Index("uq_session_entretien_en_cours", "utilisateur_id", "formation_id", unique=True,
              postgresql_where=text("statut = 'en_cours'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id", ondelete="CASCADE"), index=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formation.id", ondelete="CASCADE"), index=True)
    preinscription_id: Mapped[int | None] = mapped_column(ForeignKey("preinscription.id", ondelete="SET NULL"))
    statut: Mapped[str] = mapped_column(String(20), server_default="en_cours")
    nb_questions_prevues: Mapped[int] = mapped_column(Integer)
    date_debut: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_derniere_activite: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_fin: Mapped[datetime | None] = mapped_column(TZ)


class ReponseEntretien(Base):
    __tablename__ = "reponse_entretien"
    __table_args__ = (
        UniqueConstraint("session_id", "ordre"),
        CheckConstraint("origine IN ('banque','generee')", name="origine"),
        CheckConstraint("type_question IN ('ouverte','choix_multiple')", name="type_question"),
        CheckConstraint("difficulte IN ('facile','moyen','difficile')", name="difficulte"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("session_entretien.id", ondelete="CASCADE"), index=True)
    ordre: Mapped[int] = mapped_column(Integer)                  # 1, 2, 3… : ordre de passage
    origine: Mapped[str] = mapped_column(String(10))             # banque ou generee (par l'IA)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("question_entretien.id", ondelete="SET NULL"))
    # Copie de la question au moment où elle a été posée.
    enonce: Mapped[str] = mapped_column(Text)
    type_question: Mapped[str] = mapped_column(String(20))
    options: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    bonne_option: Mapped[int | None] = mapped_column(Integer)
    reponse_reference: Mapped[str] = mapped_column(Text)
    elements_attendus: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    competence: Mapped[str] = mapped_column(String(100))
    difficulte: Mapped[str] = mapped_column(String(10))
    points: Mapped[float] = mapped_column(Numeric(5, 2))
    # Réponse du candidat.
    reponse_texte: Mapped[str | None] = mapped_column(Text)
    reponse_option: Mapped[int | None] = mapped_column(Integer)
    date_pose: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_reponse: Mapped[datetime | None] = mapped_column(TZ)