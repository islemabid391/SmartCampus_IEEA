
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
from app.services import orientation_service
from app.agents.decision import decider_workflow
from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    IntentResult,
    RouteDecision,
)


# SA-66 : informations indispensables à une recommandation (diplôme, niveau, domaine, objectif).
CHAMPS_PROFIL_OBLIGATOIRES = list(orientation_service.CHAMPS_OBLIGATOIRES)


def profil_du_message(intention: IntentResult) -> dict:
    """Informations de profil extraites du message par le classificateur (SA-66)."""
    patch = getattr(intention, "profile_patch", None)
    return patch.model_dump(exclude_none=True) if patch is not None else {}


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
        memoire: dict | None = None,
    ) -> SupervisionResult:
        """Analyse une question et détermine son workflow.

        utilisateur_id doit provenir de l'identité authentifiée
        par l'API. Il ne doit jamais provenir du texte utilisateur
        ou d'une extraction du LLM.
        """

        # 1. Comprendre l'intention.
        intention = self.classifier.classer(question)

        # SA-66 : le profil connu inclut ce que le candidat vient de dire dans ce message
        # (champs extraits par le classificateur LLM).
        memoire = orientation_service.fusionner_profils(memoire, profil_du_message(intention))

        # 2. Lire l'état métier du candidat authentifié.
        if utilisateur_id is None:
            dossier = self._snapshot_visiteur(memoire)
        else:
            dossier = BusinessStateManager(
                self.db
            ).construire_snapshot(utilisateur_id)
            dossier = self._completer_avec_memoire(dossier, memoire)

        # 3. Choisir le workflow sans appel LLM.
        decision = decider_workflow(intention, dossier)

        return SupervisionResult(
            intent=intention,
            dossier=dossier,
            decision=decision,
        )

    @staticmethod
    def _completer_avec_memoire(dossier: DossierSnapshot, memoire: dict | None) -> DossierSnapshot:
        """SA-66 : le profil d'orientation vient UNIQUEMENT de la conversation.

        Le profil enregistré sur le compte est ignoré : une personne qui discute depuis le
        compte d'un autre étudiant ne doit pas hériter de ses informations. L'état du
        dossier (préinscription, QCM, rendez-vous) reste celui du compte connecté.
        """
        manquants = orientation_service.champs_manquants(memoire)
        mise_a_jour: dict = {"champs_profil_manquants": manquants}
        if dossier.etape in (EtapeDossier.PROFIL_INCOMPLET, EtapeDossier.PROFIL_OK):
            mise_a_jour["etape"] = EtapeDossier.PROFIL_INCOMPLET if manquants else EtapeDossier.PROFIL_OK
        return dossier.model_copy(update=mise_a_jour)

    @staticmethod
    def _snapshot_visiteur(memoire: dict | None = None) -> DossierSnapshot:
        """État d'un visiteur non authentifié : son profil vient de la conversation (SA-66)."""

        manquants = orientation_service.champs_manquants(memoire)
        return DossierSnapshot(
            etape=EtapeDossier.PROFIL_INCOMPLET if manquants else EtapeDossier.PROFIL_OK,
            champs_profil_manquants=manquants,
            formation_choisie_id=None,
            preinscription_statut=None,
            qcm_statut=None,
            rdv_statut=None,
            derniere_activite_utc=None,
        )
