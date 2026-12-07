from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EtatSynchronisation(BaseModel):
    worker_actif: bool
    en_attente: int
    en_cours: int
    termine: int
    echec: int


class TacheResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    version_id: int | None
    type_operation: str
    statut: str
    nb_chunks: int
    nb_tentatives: int
    message_erreur: str | None
    date_debut: datetime | None
    date_fin: datetime | None
