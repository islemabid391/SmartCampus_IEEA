
from unittest.mock import Mock

import pytest
from pydantic import Field

from app.agents.orchestrator import AgentOrchestrator
from app.agents.selector.schemas import ToolPlan
from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    StatutOutil,
    ToolContext,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.executor import ToolExecutor
from app.agents.tools.registry import ToolRegistry


class ArgumentsDemo(OutilEntree):
    formation_id: int = Field(
        description="Identifiant de la formation"
    )


@pytest.fixture
def contexte():
    return ToolContext(
        db=None,
        role="candidat",
        utilisateur_id=1,
        candidat_id=1,
        session_id=None,
        conversation_id=10,
        workflow="rag",
        trace_id="test-trace",
    )


@pytest.fixture
def orchestrateur():
    registre = ToolRegistry()

    def handler(ctx, args):
        return ToolResult.ok(
            "outil_demo",
            {"formation_id": args.formation_id},
        )

    registre.enregistrer(
        ToolSpec(
            nom="outil_demo",
            description="Outil de démonstration.",
            exemples=("Donne les informations.",),
            schema_entree=ArgumentsDemo,
            niveau=NiveauAction.LECTURE,
            roles_autorises=frozenset({"candidat"}),
            workflows=frozenset({"rag"}),
            timeout_s=5.0,
            handler=handler,
        )
    )

    selector = Mock()
    executor = ToolExecutor(registre)

    agent = AgentOrchestrator(selector, executor)

    return agent, selector


def test_decision_aucun(orchestrateur, contexte):
    agent, selector = orchestrateur

    selector.selectionner.return_value = ToolPlan(
        decision="aucun",
        raison="Aucun outil nécessaire.",
    )

    resultat = agent.traiter("Bonjour", contexte)

    assert resultat.decision == "aucun"
    assert resultat.resultat is None


def test_decision_clarification(orchestrateur, contexte):
    agent, selector = orchestrateur

    selector.selectionner.return_value = ToolPlan(
        decision="clarification",
        question_clarification="Quelle formation ?",
    )

    resultat = agent.traiter(
        "Je veux des informations",
        contexte,
    )

    assert resultat.decision == "clarification"
    assert (
        resultat.question_clarification
        == "Quelle formation ?"
    )
    assert resultat.resultat is None


def test_execution_outil(orchestrateur, contexte):
    agent, selector = orchestrateur

    selector.selectionner.return_value = ToolPlan(
        decision="outil",
        outil="outil_demo",
        arguments={"formation_id": 12},
    )

    resultat = agent.traiter(
        "Informations formation",
        contexte,
    )

    assert resultat.decision == "outil"
    assert resultat.resultat is not None
    assert resultat.resultat.statut is StatutOutil.OK
    assert resultat.resultat.donnees == {
        "formation_id": 12
    }


def test_action_officielle_transmet_confirmation_requise(
    contexte,
):
    registre = ToolRegistry()

    registre.enregistrer(
        ToolSpec(
            nom="outil_officiel",
            description="Action officielle de démonstration.",
            exemples=("Confirmer mon inscription.",),
            schema_entree=ArgumentsDemo,
            niveau=NiveauAction.OFFICIELLE,
            roles_autorises=frozenset({"candidat"}),
            workflows=frozenset({"rag"}),
            timeout_s=5.0,
            handler=lambda ctx, args: ToolResult.ok(
                "outil_officiel",
                {},
            ),
        )
    )

    selector = Mock()
    selector.selectionner.return_value = ToolPlan(
        decision="outil",
        outil="outil_officiel",
        arguments={"formation_id": 12},
    )

    agent = AgentOrchestrator(
        selector,
        ToolExecutor(registre),
    )

    resultat = agent.traiter("Confirmer", contexte)

    assert resultat.resultat is not None
    assert (
        resultat.resultat.statut
        is StatutOutil.CONFIRMATION_REQUISE
    )
