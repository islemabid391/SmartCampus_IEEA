"""Schémas des documents officiels (SA-41 / SA-42)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TypeDocument = Literal["brochure", "faq", "reglement", "tarifs", "autre"]
StatutPublication = Literal["brouillon", "publie", "archive"]


class DocumentUpdate(BaseModel):
    """Modification des informations d'un document (seuls les champs envoyés changent)."""

    titre: str | None = Field(default=None, min_length=1, max_length=255)
    type_document: TypeDocument | None = None
    formation_id: int | None = Field(default=None, gt=0)
    langue: str | None = Field(default=None, max_length=20)


class VersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero_version: int
    nom_fichier: str
    format: str
    taille_octets: int
    empreinte: str
    est_courante: bool
    commentaire: str | None
    importee_par_id: int | None
    date_import: datetime


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    etablissement_id: int
    formation_id: int | None
    titre: str
    type_document: TypeDocument
    langue: str | None
    statut_publication: StatutPublication
    date_creation: datetime
    date_maj: datetime


class DocumentDetailResponse(DocumentResponse):
    """Document avec l'historique de ses versions (la plus récente en premier)."""

    versions: list[VersionResponse]


class HistoriqueResponse(BaseModel):
    """Une ligne du journal des changements d'un document (SA-48)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    version_id: int | None
    objet: Literal["document", "version"]
    type_operation: Literal["ajout", "modification", "suppression"]
    utilisateur_id: int | None
    details: dict
    tache_id: int | None
    date_changement: datetime
