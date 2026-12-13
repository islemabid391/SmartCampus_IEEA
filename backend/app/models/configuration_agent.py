"""Configuration de l'agent IA (SA-67) : outils métier et sources autorisés.

Une seule ligne (id = 1) : la configuration s'applique à tout l'assistant.
Sans ligne en base, tout est autorisé (comportement d'origine).
"""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class ConfigurationAgent(Base):
    __tablename__ = "configuration_agent"
    __table_args__ = (CheckConstraint("id = 1", name="ligne_unique"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outils_autorises: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    sources_autorisees: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    date_maj: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    maj_par_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="SET NULL"), nullable=True
    )