
"""Résultat d'une étape d'outil (SA-62).

L'ancien orchestrateur du « mode direct » a été remplacé par la boucle unique
(react.ReActLoop avec 1 étape) : ce module ne garde que le format du résultat.
"""

from dataclasses import dataclass

from app.agents.selector.schemas import ToolPlan
from app.agents.tools.base import ToolResult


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
