"""Veille des sites officiels (architecture, révision 3, §12.5).

Une ligne par page officielle surveillée (URL des fiches de formation du catalogue) :
empreinte du texte, montants affichés et état de la dernière vérification.
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class VeillePage(Base):
    __tablename__ = "veille_page"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    empreinte: Mapped[str | None] = mapped_column(String(64))          # SHA-256 du texte visible
    montants: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    statut: Mapped[str] = mapped_column(String(20), nullable=False)     # nouvelle, inchangee, modifiee, inaccessible
    echecs_consecutifs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    derniere_verification: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dernier_changement: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))