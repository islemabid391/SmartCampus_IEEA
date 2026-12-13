"""Modèles ORM pour les dossiers et matières d'équivalence (SA-70)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base

TZ = DateTime(timezone=True)


class DocumentEquivalence(Base):
    """Fichier déposé par le candidat pour une demande d'équivalence (relevé ou programme)."""

    __tablename__ = "document_equivalence"
    __table_args__ = (
        CheckConstraint(
            "type_document IN ('releve','programme')",
            name="type_document",
        ),
        CheckConstraint(
            "statut_extraction IN ('en_attente','ok','partielle','illisible')",
            name="statut_extraction",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(
        ForeignKey("demande_equivalence.id", ondelete="CASCADE"),
        index=True,
    )
    type_document: Mapped[str] = mapped_column(String(20))
    nom_fichier: Mapped[str] = mapped_column(String(255))
    chemin_fichier: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(100))
    taille_octets: Mapped[int] = mapped_column(BigInteger)
    empreinte: Mapped[str] = mapped_column(String(64))
    statut_extraction: Mapped[str] = mapped_column(
        String(20),
        server_default="en_attente",
    )
    message_extraction: Mapped[str | None] = mapped_column(Text)
    date_depot: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class MatiereCandidat(Base):
    """Matière extraite d'un document ou ajoutée/corrigée par le candidat."""

    __tablename__ = "matiere_candidat"
    __table_args__ = (
        CheckConstraint(
            "origine IN ('extraite','corrigee','ajoutee')",
            name="origine",
        ),
        CheckConstraint(
            "confiance IN ('haute','faible')",
            name="confiance",
        ),
        CheckConstraint(
            "credits IS NULL OR credits >= 0",
            name="credits_positifs",
        ),
        CheckConstraint(
            "volume_horaire IS NULL OR volume_horaire >= 0",
            name="volume_positif",
        ),
        CheckConstraint(
            "note IS NULL OR (note >= 0 AND note <= 20)",
            name="note_valide",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(
        ForeignKey("demande_equivalence.id", ondelete="CASCADE"),
        index=True,
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("document_equivalence.id", ondelete="SET NULL"),
        index=True,
    )
    intitule: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    credits: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    volume_horaire: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    note: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    origine: Mapped[str] = mapped_column(String(20), server_default="extraite")
    confiance: Mapped[str] = mapped_column(String(20), server_default="haute")
    date_maj: Mapped[datetime] = mapped_column(
        TZ,
        server_default=func.now(),
        onupdate=func.now(),
    )
