from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    langue_detectee: str | None
    date_creation: datetime


class MessageCreate(BaseModel):
    contenu: str = Field(min_length=1, max_length=5000)
    langue: str | None = Field(default=None, max_length=20)


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    contenu: str
    langue: str | None
    date_creation: datetime
    date_expiration: datetime | None


class MemoireResponse(BaseModel):
    informations: dict
    infos_manquantes: list[str]


class ChatRequest(BaseModel):
    contenu: str = Field(min_length=1, max_length=5000)
    langue: str | None = Field(default=None, max_length=20)


class SourceReponse(BaseModel):
    """Référence d'un passage officiel utilisé pour étayer la réponse."""

    document_id: int | None = None
    titre_document: str
    type_document: str | None = None
    version_id: int | None = None
    numero_version: int | None = None
    nom_fichier: str | None = None
    page_debut: int | None = None
    page_fin: int | None = None
    section: str | None = None
    citation: str
    score: float = 0.0


class ChatResponse(BaseModel):
    """Réponse de l'assistant à une question du visiteur ou du candidat."""

    reponse: MessageResponse
    modele: str
    duree_ms: int
    tronquee: bool  # True si la réponse a été coupée par la limite de longueur
    sources: list[SourceReponse] = Field(default_factory=list)
    source_fiable_trouvee: bool = False
    # SA-76 : récapitulatif d'une démarche (préinscription, rendez-vous) en attente de confirmation
    action_en_attente: dict | None = None