
"""Superviseur minimal du système agentique SmartCampus.

SA-62 :
- classification de l'intention ;
- lecture de l'état métier ;
- sélection déterministe du workflow.

Aucune écriture en base et aucune action officielle.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.agents.business_state import BusinessStateManager
from app.agents.intent_classifier import IntentClassifier
from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    IntentResult,
    RouteDecision,
    route,
)


CHAMPS_PROFIL_OBLIGATOIRES = [
    "niveau_scolaire",
    "section_bac",
    "moyenne",
    "matieres_preferees",
    "centres_interet",
    "objectif_professionnel",
    "contraintes",
]


@dataclass(frozen=True)
class SupervisionResult:
    """Résultat complet de la supervision d'un message."""

    intent: IntentResult
    dossier: DossierSnapshot
    decision: RouteDecision


class AgentSupervisor:
    """Coordonne le classificateur, l'état métier et le routeur."""

    def __init__(
        self,
        db: Session,
        classifier: IntentClassifier | None = None,
    ):
        self.db = db
        self.classifier = classifier or IntentClassifier()

    def traiter(
        self,
        question: str,
        utilisateur_id: int | None = None,
    ) -> SupervisionResult:
        """Analyse une question et détermine son workflow.

        utilisateur_id doit provenir de l'identité authentifiée
        par l'API. Il ne doit jamais provenir du texte utilisateur
        ou d'une extraction du LLM.
        """

        # 1. Comprendre l'intention.
        intention = self.classifier.classer(question)

        # 2. Lire l'état métier du candidat authentifié.
        if utilisateur_id is None:
            dossier = self._snapshot_visiteur()
        else:
            dossier = BusinessStateManager(
                self.db
            ).construire_snapshot(utilisateur_id)

        # 3. Choisir le workflow sans appel LLM.
        decision = route(intention, dossier)

        return SupervisionResult(
            intent=intention,
            dossier=dossier,
            decision=decision,
        )

    @staticmethod
    def _snapshot_visiteur() -> DossierSnapshot:
        """Crée un état minimal pour un visiteur non authentifié."""

        return DossierSnapshot(
            etape=EtapeDossier.PROFIL_INCOMPLET,
            champs_profil_manquants=(
                CHAMPS_PROFIL_OBLIGATOIRES.copy()
            ),
            formation_choisie_id=None,
            preinscription_statut=None,
            qcm_statut=None,
            rdv_statut=None,
            derniere_activite_utc=None,
        )
