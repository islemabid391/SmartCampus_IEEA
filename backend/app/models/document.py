from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index,
    Integer, String, Text, UniqueConstraint, func, text,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base

TZ = DateTime(timezone=True)


class Document(Base):
    __tablename__ = "document"
    __table_args__ = (
        CheckConstraint(
            "type_document IN ('brochure','faq','reglement','tarifs','autre')",
            name="type_document",
        ),
               CheckConstraint("statut IN ('actif','archive','supprime')", name="statut"),
        CheckConstraint(
            "statut_publication IN ('brouillon','publie','archive')",
            name="statut_publication",
        ),
        Index("ix_document_publication", "statut_publication", "statut"),   # SA-46 : filtre de recherche
    )
    
    id: Mapped[int] = mapped_column(primary_key=True)
    etablissement_id: Mapped[int] = mapped_column(
        ForeignKey("etablissement.id", ondelete="RESTRICT"), index=True
    )
    formation_id: Mapped[int | None] = mapped_column(
        ForeignKey("formation.id", ondelete="SET NULL"), index=True
    )
    titre: Mapped[str] = mapped_column(String(255))
    type_document: Mapped[str] = mapped_column(String(30))
    langue: Mapped[str | None] = mapped_column(String(20))
    statut: Mapped[str] = mapped_column(String(20), server_default="actif")
    # SA-42 : brouillon (invisible pour les étudiants), publie, archive (retiré)
    statut_publication: Mapped[str] = mapped_column(String(20), server_default="brouillon")
    date_creation: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_maj: Mapped[datetime] = mapped_column(TZ, server_default=func.now(), onupdate=func.now())


class VersionDocument(Base):
    __tablename__ = "version_document"
    __table_args__ = (
        UniqueConstraint("document_id", "numero_version", name="document_numero"),
        CheckConstraint("numero_version >= 1", name="numero_positif"),
        CheckConstraint("taille_octets >= 0", name="taille_positive"),
        # une seule version courante par document
        Index(
            "uq_version_courante", "document_id",
            unique=True, postgresql_where=text("est_courante"),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("document.id", ondelete="CASCADE"), index=True
    )
    importee_par_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="SET NULL"), index=True
    )
    numero_version: Mapped[int] = mapped_column(Integer)
    nom_fichier: Mapped[str] = mapped_column(String(255))
    url_fichier: Mapped[str] = mapped_column(String(500))
    format: Mapped[str] = mapped_column(String(20))
    taille_octets: Mapped[int] = mapped_column(BigInteger)
    empreinte: Mapped[str] = mapped_column(String(64))
    est_courante: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    commentaire: Mapped[str | None] = mapped_column(Text)
    date_import: Mapped[datetime] = mapped_column(TZ, server_default=func.now())


class ChunkDocument(Base):
    """Passage de texte d'une version, avec son embedding et sa source (SA-45).

    La source complète (document, version, fichier) se retrouve par `version_id` ;
    le passage garde en plus ses pages et son fil d'Ariane de titres.
        L'embedding est stocké avec pgvector (SA-46) : vector(1024), index HNSW cosinus.
    """
    __tablename__ = "chunk_document"
    __table_args__ = (
        UniqueConstraint("version_id", "ordre", name="version_ordre"),
        CheckConstraint("numero_page_fin IS NULL OR numero_page IS NULL OR numero_page_fin >= numero_page",
                        name="pages_ordonnees"),
        Index("ix_chunk_document_embedding_hnsw", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("version_document.id", ondelete="CASCADE"), index=True
    )
    ordre: Mapped[int] = mapped_column(Integer)
    numero_page: Mapped[int | None] = mapped_column(Integer)          # page de début
    numero_page_fin: Mapped[int | None] = mapped_column(Integer)      # SA-45
    chemin_titres: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))  # SA-45
    texte: Mapped[str] = mapped_column(Text)
    nb_caracteres: Mapped[int] = mapped_column(Integer, server_default="0")                     # SA-45
    modele_embedding: Mapped[str | None] = mapped_column(String(100))                           # SA-45
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024))                         # SA-46 : pgvector
    date_creation: Mapped[datetime] = mapped_column(TZ, server_default=func.now())              # SA-45


class TacheSynchronisation(Base):
    __tablename__ = "tache_synchronisation"
    __table_args__ = (
        CheckConstraint(
            "type_operation IN ('ajout','modification','suppression')",
            name="type_operation",
        ),
        CheckConstraint(
            "statut IN ('en_attente','en_cours','termine','echec')",
            name="statut",
        ),
        CheckConstraint("nb_chunks >= 0 AND nb_tentatives >= 0", name="compteurs_positifs"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("document.id", ondelete="CASCADE"), index=True
    )
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("version_document.id", ondelete="SET NULL"), index=True
    )
    type_operation: Mapped[str] = mapped_column(String(20))
    statut: Mapped[str] = mapped_column(String(20), server_default="en_attente")
    nb_chunks: Mapped[int] = mapped_column(Integer, server_default="0")
    nb_tentatives: Mapped[int] = mapped_column(Integer, server_default="0")
    message_erreur: Mapped[str | None] = mapped_column(Text)
    date_debut: Mapped[datetime | None] = mapped_column(TZ)
    date_fin: Mapped[datetime | None] = mapped_column(TZ)


class HistoriqueDocument(Base):
    """Journal des changements d'un document (SA-48).

    Alimenté uniquement par les triggers PostgreSQL `sa48_journal_*` : chaque ajout,
    modification ou suppression d'un document ou d'une version y laisse une ligne, quelle
    que soit l'origine du changement. `tache_id` indique la tâche de synchronisation créée
    pour que le RAG prenne le changement en compte (NULL pour un brouillon).
    Pas de clé étrangère sur document_id / version_id : l'historique survit à la suppression.
    """
    __tablename__ = "historique_document"
    __table_args__ = (
    CheckConstraint(
        "objet IN ('document','version')",
        name="objet",
    ),
    CheckConstraint(
        "type_operation IN ('ajout','modification','suppression')",
        name="type_operation",
    ),
    Index(
        "ix_historique_document_document",
        "document_id",
        text("date_changement DESC"),
    ),
    Index(
        "ix_historique_document_tache",
        "tache_id",
    ),
)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    document_id: Mapped[int] = mapped_column(Integer)
    version_id: Mapped[int | None] = mapped_column(Integer)
    objet: Mapped[str] = mapped_column(String(20))
    type_operation: Mapped[str] = mapped_column(String(20))
    utilisateur_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateur.id", ondelete="SET NULL")
    )
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    tache_id: Mapped[int | None] = mapped_column(
    ForeignKey("tache_synchronisation.id", ondelete="SET NULL")
     )
    date_changement: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
