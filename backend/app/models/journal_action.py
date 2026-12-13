
"""Journal d'audit des actions de l'agent (SA-63).

Le journal conserve des métadonnées techniques et des identifiants internes.
Il ne doit jamais contenir de jeton, mot de passe, contenu de message
ou donnée personnelle inutile.
"""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class JournalAction(Base):
    __tablename__ = "journal_action"

    __table_args__ = (
        Index(
            "ix_journal_action_conversation_date",
            "conversation_id",
            "date_creation",
        ),
        Index(
            "ix_journal_action_utilisateur_date",
            "utilisateur_id",
            "date_creation",
        ),
        Index(
            "ix_journal_action_outil_date",
            "outil",
            "date_creation",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    trace_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )

    evenement: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    outil: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    statut: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    utilisateur_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="SET NULL"),
        nullable=True,
    )

    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversation.id", ondelete="SET NULL"),
        nullable=True,
    )

    duree_ms: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    details: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    date_creation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
