"""Boucle unique limitée à une étape : l'ancien « mode direct » (remplace test_orchestrator.py).

Une question simple passe par la même boucle que ReAct, avec max_etapes=1 :
le sélecteur choisit une seule action, l'exécuteur la contrôle et l'exécute.
"""

from unittest.mock import Mock

import pytest
from pydantic import Field

from app.agents.react import ARRET_CLARIFICATION, ARRET_TERMINE, ReActLoop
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
    formation_id: int = Field(description="Identifiant de la formation")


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


def _registre(nom: str, niveau: NiveauAction) -> ToolRegistry:
    registre = ToolRegistry()
    registre.enregistrer(
        ToolSpec(
            nom=nom,
            description="Outil de démonstration.",
            exemples=("Donne les informations.",),
            schema_entree=ArgumentsDemo,
            niveau=niveau,
            roles_autorises=frozenset({"candidat"}),
            workflows=frozenset({"rag"}),
            timeout_s=5.0,
            handler=lambda ctx, args: ToolResult.ok(nom, {"formation_id": args.formation_id}),
        )
    )
    return registre


@pytest.fixture
def boucle():
    selector = Mock()
    return ReActLoop(selector, ToolExecutor(_registre("outil_demo", NiveauAction.LECTURE)), max_etapes=1), selector


def test_decision_aucun(boucle, contexte):
    agent, selector = boucle
    selector.selectionner.return_value = ToolPlan(decision="aucun", raison="Aucun outil nécessaire.")

    trace = agent.executer("Bonjour", contexte)

    assert trace.etapes == []
    assert trace.raison_arret == ARRET_TERMINE
    assert trace.orchestrations() == []


def test_decision_clarification(boucle, contexte):
    agent, selector = boucle
    selector.selectionner.return_value = ToolPlan(
        decision="clarification", question_clarification="Quelle formation ?"
    )

    trace = agent.executer("Je veux des informations", contexte)

    assert trace.raison_arret == ARRET_CLARIFICATION
    assert [o.question_clarification for o in trace.orchestrations()] == ["Quelle formation ?"]


def test_execution_outil(boucle, contexte):
    agent, selector = boucle
    selector.selectionner.return_value = ToolPlan(
        decision="outil", outil="outil_demo", arguments={"formation_id": 12}
    )

    trace = agent.executer("Informations formation", contexte)

    [orchestration] = trace.orchestrations()
    assert orchestration.decision == "outil"
    assert orchestration.resultat.statut is StatutOutil.OK
    assert orchestration.resultat.donnees == {"formation_id": 12}


def test_une_seule_etape_sans_second_choix(boucle, contexte):
    """Avec une étape, le sélecteur n'est jamais consulté pour une étape suivante."""
    agent, selector = boucle
    selector.selectionner.return_value = ToolPlan(
        decision="outil", outil="outil_demo", arguments={"formation_id": 12}
    )

    agent.executer("Informations formation", contexte, besoins=frozenset({"tarifs", "admission"}))

    selector.selectionner.assert_called_once()
    selector.selectionner_suivant.assert_not_called()


def test_action_officielle_transmet_confirmation_requise(contexte):
    selector = Mock()
    selector.selectionner.return_value = ToolPlan(
        decision="outil", outil="outil_officiel", arguments={"formation_id": 12}
    )
    agent = ReActLoop(selector, ToolExecutor(_registre("outil_officiel", NiveauAction.OFFICIELLE)), max_etapes=1)

    trace = agent.executer("Confirmer", contexte)

    assert trace.etapes[0].resultat.statut is StatutOutil.CONFIRMATION_REQUISE
