"""Action préparée par l'agent, en attente de la confirmation explicite du candidat (SA-76).

L'agent ne modifie jamais un dossier lui-même : il collecte les informations dans cette table
(statut « collecte »), présente un récapitulatif (« a_confirmer »), puis le candidat confirme
via l'API. Seule la confirmation déclenche l'écriture réelle (préinscription, rendez-vous).
"""
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.models.utilisateur import TZ

TYPES = ("preinscription", "rendez_vous")
STATUTS = ("collecte", "a_confirmer", "en_execution", "executee", "annulee", "expiree", "echouee")
STATUTS_ACTIFS = ("collecte", "a_confirmer", "en_execution")


class ActionAgent(Base):
    __tablename__ = "action_agent"
    __table_args__ = (
        CheckConstraint("type_action IN ('preinscription','rendez_vous')", name="type_action"),
        CheckConstraint(
            "statut IN ('collecte','a_confirmer','en_execution','executee','annulee','expiree','echouee')",
            name="statut",
        ),
        # Une seule démarche active par candidat, conversation et type.
        Index("uq_action_agent_active", "utilisateur_id", "conversation_id", "type_action", unique=True,
              postgresql_where=text("statut IN ('collecte','a_confirmer','en_execution')")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversation.id", ondelete="CASCADE"), index=True)
    type_action: Mapped[str] = mapped_column(String(30))
    statut: Mapped[str] = mapped_column(String(20), server_default="collecte")
    payload: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    resultat: Mapped[dict | None] = mapped_column(JSONB)
    date_creation: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_modification: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    date_expiration: Mapped[datetime] = mapped_column(TZ)
    date_confirmation: Mapped[datetime | None] = mapped_column(TZ)
