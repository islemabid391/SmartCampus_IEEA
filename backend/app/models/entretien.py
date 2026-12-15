"""Banque de questions et critères d'évaluation de l'entretien intelligent (SA-78, story SA-77).

Chaque formation a sa propre banque :
- des questions (ouvertes ou à choix multiple) avec une réponse de référence, les éléments
  attendus dans une bonne réponse, la compétence évaluée, un niveau de difficulté et des points ;
- des critères de notation pondérés (exactitude, raisonnement, clarté, motivation...).

Les réponses de référence ne sont jamais montrées au candidat : seule l'API responsable les expose.
"""
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import TimestampMixin
from app.db.session import Base

TYPES_QUESTION = ("ouverte", "choix_multiple")
DIFFICULTES = ("facile", "moyen", "difficile")


class QuestionEntretien(TimestampMixin, Base):
    __tablename__ = "question_entretien"
    __table_args__ = (
        CheckConstraint("type_question IN ('ouverte','choix_multiple')", name="type_question"),
        CheckConstraint("difficulte IN ('facile','moyen','difficile')", name="difficulte"),
        CheckConstraint("points > 0", name="points_positifs"),
        # Une question ouverte n'a pas d'options ; une question à choix multiple en a, avec la bonne.
        CheckConstraint(
            "(type_question = 'ouverte' AND options IS NULL AND bonne_option IS NULL) OR "
            "(type_question = 'choix_multiple' AND options IS NOT NULL AND bonne_option >= 0)",
            name="options_coherentes",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formation.id", ondelete="CASCADE"), index=True)
    enonce: Mapped[str] = mapped_column(Text)
    type_question: Mapped[str] = mapped_column(String(20), server_default="ouverte")
    reponse_reference: Mapped[str] = mapped_column(Text)
    elements_attendus: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # none_as_null : None devient un vrai NULL SQL (et non le JSON « null ») pour la contrainte ci-dessus.
    options: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    bonne_option: Mapped[int | None] = mapped_column(Integer)
    competence: Mapped[str] = mapped_column(String(100), index=True)
    difficulte: Mapped[str] = mapped_column(String(10), index=True)
    points: Mapped[float] = mapped_column(Numeric(5, 2), server_default="1")
    actif: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    cree_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id", ondelete="SET NULL"))


class CritereEvaluation(TimestampMixin, Base):
    __tablename__ = "critere_evaluation"
    __table_args__ = (
        UniqueConstraint("formation_id", "nom"),
        CheckConstraint("poids > 0 AND poids <= 100", name="poids"),
        CheckConstraint("note_max BETWEEN 1 AND 20", name="note_max"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formation.id", ondelete="CASCADE"), index=True)
    nom: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    poids: Mapped[float] = mapped_column(Numeric(5, 2))          # en %, la somme des critères actifs = 100
    note_max: Mapped[int] = mapped_column(Integer, server_default="5")   # échelle de notation (0..note_max)
    actif: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    cree_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id", ondelete="SET NULL"))