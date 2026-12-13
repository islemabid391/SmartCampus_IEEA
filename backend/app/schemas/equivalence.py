"""Schémas Pydantic pour les dossiers, documents et matières d'équivalence (SA-70)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DemandeEquivalenceCreate(BaseModel):
    formation_id: int = Field(gt=0)
    diplome_origine: str = Field(min_length=2, max_length=255)


class DocumentEquivalenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demande_id: int
    type_document: str
    nom_fichier: str
    mime_type: str
    taille_octets: int
    empreinte: str
    statut_extraction: str
    message_extraction: str | None
    date_depot: datetime


class MatiereCandidatCreate(BaseModel):
    intitule: str = Field(min_length=1, max_length=255)
    description: str | None = None
    credits: Decimal | None = Field(default=None, ge=0)
    volume_horaire: Decimal | None = Field(default=None, ge=0)
    note: Decimal | None = Field(default=None, ge=0, le=20)
    document_id: int | None = Field(default=None, gt=0)


class MatiereCandidatUpdate(BaseModel):
    intitule: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    credits: Decimal | None = Field(default=None, ge=0)
    volume_horaire: Decimal | None = Field(default=None, ge=0)
    note: Decimal | None = Field(default=None, ge=0, le=20)


class MatiereCandidatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    demande_id: int
    document_id: int | None
    intitule: str
    description: str | None
    credits: Decimal | None
    volume_horaire: Decimal | None
    note: Decimal | None
    origine: str
    confiance: str
    date_maj: datetime


class DepotDocumentEquivalenceResponse(BaseModel):
    document: DocumentEquivalenceResponse
    matieres_proposees: list[MatiereCandidatResponse] = Field(default_factory=list)
    avertissements: list[str] = Field(default_factory=list)


class DemandeEquivalenceResume(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    utilisateur_id: int
    formation_id: int
    diplome_origine: str
    statut: str
    decision: str | None
    date_creation: datetime


class DemandeEquivalenceDetail(DemandeEquivalenceResume):
    documents: list[DocumentEquivalenceResponse] = Field(default_factory=list)
    matieres: list[MatiereCandidatResponse] = Field(default_factory=list)
