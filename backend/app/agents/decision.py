"""Router unique de l'agent.

Architecture : question → regex → LLM (si besoin) → ROUTER → boucle d'outils → exécuteur.

Toutes les décisions de routage passent par ce module, en deux étapes :
1. decider_workflow  : QUEL processus (information, orientation, démarche...), selon
   l'intention et l'état du dossier (règles de router.route) ;
2. decider_execution : COMMENT l'exécuter, c'est-à-dire combien d'étapes la boucle
   d'outils peut faire, selon les besoins de la question (règles de mode_router) :
   - 0 étape  : aucun outil (clarification, hors sujet) ;
   - 1 étape  : une seule information demandée (ancien « mode direct ») ;
   - N étapes : plusieurs informations (boucle ReAct, N = agent_react_max_etapes).

Les deux étapes sont séparées dans le temps : le workflow est choisi au début du message
(il décide aussi du RAG et des consignes), l'exécution juste avant d'appeler les outils
(elle dépend du RAG correctif). Fonctions pures : aucune base, aucun appel LLM ; les
besoins détectés par le LLM (agents/besoins.py) sont fournis en paramètre.
"""

from dataclasses import dataclass

from app.agents.mode_router import ModeDecision, ModeExecution, choisir_mode
from app.agents.router import (
    DossierSnapshot,
    IntentResult,
    RouteDecision,
    WorkflowId,
    route,
)

# Workflows où l'agent peut appeler des outils (les autres répondent sans outil).
WORKFLOWS_AVEC_OUTILS = frozenset({
    WorkflowId.PROFIL,
    WorkflowId.ORIENTATION,
    WorkflowId.RAG,
    WorkflowId.ADMISSION,
    WorkflowId.SUIVI,
})


@dataclass(frozen=True)
class DecisionExecution:
    """Décision complète pour un message : workflow + nombre d'étapes de la boucle."""

    route: RouteDecision
    mode: ModeDecision
    max_etapes: int

    @property
    def workflow(self) -> WorkflowId:
        return self.route.workflow

    @property
    def besoins(self) -> frozenset[str]:
        return self.mode.besoins

    @property
    def est_react(self) -> bool:
        return self.mode.mode is ModeExecution.REACT


def decider_workflow(intent: IntentResult, dossier: DossierSnapshot) -> RouteDecision:
    """Étape 1 : le workflow (règles de router.route)."""
    return route(intent, dossier)


def decider_execution(
    decision_workflow: RouteDecision,
    question: str,
    *,
    besoins: frozenset[str] | None = None,
    rag_insuffisant: bool = False,
    react_actif: bool = True,
    max_etapes_react: int = 3,
) -> DecisionExecution:
    """Étape 2 : le nombre d'étapes de la boucle d'outils (règles de mode_router.choisir_mode)."""
    if max_etapes_react < 1:
        raise ValueError("max_etapes_react doit être au moins 1.")

    mode = choisir_mode(
        decision_workflow,
        question,
        rag_insuffisant=rag_insuffisant,
        react_actif=react_actif,
        besoins=besoins,
    )
    if decision_workflow.workflow not in WORKFLOWS_AVEC_OUTILS:
        max_etapes = 0
    elif mode.mode is ModeExecution.REACT:
        max_etapes = max_etapes_react
    else:
        max_etapes = 1
    return DecisionExecution(route=decision_workflow, mode=mode, max_etapes=max_etapes)
