
"""Orchestration du sélecteur et de l'exécuteur (SA-62)."""

from dataclasses import dataclass

from app.agents.selector.schemas import ToolPlan
from app.agents.selector.selector import ToolSelector
from app.agents.tools.base import ToolContext, ToolResult
from app.agents.tools.executor import ToolExecutor


@dataclass
class OrchestrationResult:
    """Résultat du traitement d'une demande par l'agent."""

    plan: ToolPlan
    resultat: ToolResult | None = None

    @property
    def decision(self) -> str:
        return self.plan.decision

    @property
    def question_clarification(self) -> str | None:
        return self.plan.question_clarification


class AgentOrchestrator:
    """Coordonne la sélection et l'exécution des outils métier."""

    def __init__(
        self,
        selector: ToolSelector,
        executor: ToolExecutor,
    ) -> None:
        self.selector = selector
        self.executor = executor

    def traiter(
        self,
        question: str,
        contexte: ToolContext,
    ) -> OrchestrationResult:
        # 1. Le sélecteur choisit une action.
        plan = self.selector.selectionner(
            question=question,
            role=contexte.role,
            workflow=contexte.workflow,
        )

        # 2. Aucune action métier nécessaire.
        if plan.decision == "aucun":
            return OrchestrationResult(plan=plan)

        # 3. Une précision est nécessaire.
        if plan.decision == "clarification":
            return OrchestrationResult(plan=plan)

        # 4. Exécuter uniquement le plan validé.
        resultat = self.executor.executer(
            nom=plan.outil,
            arguments=plan.arguments,
            contexte=contexte,
        )

        return OrchestrationResult(
            plan=plan,
            resultat=resultat,
        )
