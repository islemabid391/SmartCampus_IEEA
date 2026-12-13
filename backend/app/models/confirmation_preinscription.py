"""Modèle des confirmations de préinscription (SA-63)."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class ConfirmationPreinscription(Base):
    __tablename__ = "confirmation_preinscription"

    __table_args__ = (
       Index(
    "ix_confirmation_preinscription_utilisateur_creation",
    "utilisateur_id",
    "date_creation",
),
       Index(
    "ix_confirmation_preinscription_conversation_id",
    "conversation_id",
),
       Index(
    "ix_confirmation_preinscription_formation_id",
    "formation_id",
),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )

    utilisateur_id: Mapped[int] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversation.id", ondelete="CASCADE"),
        nullable=False,
    )

    formation_id: Mapped[int] = mapped_column(
        ForeignKey("formation.id", ondelete="RESTRICT"),
        nullable=False,
    )

    preinscription_id: Mapped[int | None] = mapped_column(
        ForeignKey("preinscription.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )

    date_creation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    date_expiration: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    date_consommation: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    date_annulation: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )