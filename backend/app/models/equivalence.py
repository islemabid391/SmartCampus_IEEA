"""Modèles ORM pour les dossiers et matières d'équivalence (SA-70)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Integer,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB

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
class RapportEquivalence(Base):
    __tablename__ = "rapport_equivalence"
    __table_args__ = (
        UniqueConstraint("demande_id", "version", name="uq_rapport_equivalence_demande_version"),
        CheckConstraint(
            "taux_indicatif >= 0 AND taux_indicatif <= 100",
            name="ck_rapport_equivalence_taux_bornes",
        ),
        CheckConstraint(
            "statut IN ('a_examiner', 'valide', 'refuse')",
            name="ck_rapport_equivalence_statut",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(
        ForeignKey("demande_equivalence.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    formation_cible_id: Mapped[int] = mapped_column(
        ForeignKey("formation.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    taux_indicatif: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    methode: Mapped[str] = mapped_column(String(64), nullable=False)
    avertissements: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    statut: Mapped[str] = mapped_column(String(20), nullable=False, default="a_examiner")
    decide_par_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="SET NULL"), nullable=True
    )
    date_decision: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    commentaire_decision: Mapped[str | None] = mapped_column(Text, nullable=True)
    date_generation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CorrespondanceEquivalence(Base):
    __tablename__ = "correspondance_equivalence"
    __table_args__ = (
        CheckConstraint(
            "statut IN ('couverte', 'partielle', 'manquante')",
            name="ck_correspondance_equivalence_statut",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(
        ForeignKey("rapport_equivalence.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matiere_officielle_id: Mapped[int] = mapped_column(
        ForeignKey("matiere.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    matiere_candidat_id: Mapped[int | None] = mapped_column(
        ForeignKey("matiere_candidat.id", ondelete="SET NULL"), nullable=True
    )
    score_contenu: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    score_credits: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    score_volume: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    score_global: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    statut: Mapped[str] = mapped_column(String(20), nullable=False)
    justification: Mapped[str | None] = mapped_column(Text, nullable=True)