"""Router unique (agents/decision.py) : workflow puis nombre d'étapes de la boucle d'outils."""

import pytest

from app.agents.decision import WORKFLOWS_AVEC_OUTILS, decider_execution, decider_workflow
from app.agents.mode_router import ModeExecution
from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    Intent,
    IntentResult,
    RouteDecision,
    WorkflowId,
    route,
)

SIMPLE = "Combien coûte la licence informatique ?"
COMPOSEE = "Les conditions d'admission et les frais de la licence informatique ?"


def _route(workflow):
    return RouteDecision(workflow, "test")


@pytest.mark.parametrize(
    "intention",
    [Intent.QUESTION_PROGRAMME, Intent.SALUTATION, Intent.PREINSCRIRE, Intent.INCERTAIN],
)
def test_decider_workflow_applique_les_regles_du_router(intention):
    intent = IntentResult(intent=intention, confidence=0.99)
    dossier = DossierSnapshot(etape=EtapeDossier.PROFIL_OK)

    assert decider_workflow(intent, dossier) == route(intent, dossier)


def test_question_simple_une_etape():
    decision = decider_execution(_route(WorkflowId.RAG), SIMPLE)

    assert decision.max_etapes == 1
    assert decision.mode.mode is ModeExecution.DIRECT
    assert decision.besoins == {"tarifs"}


def test_question_composee_boucle_react():
    decision = decider_execution(_route(WorkflowId.RAG), COMPOSEE, max_etapes_react=3)

    assert decision.max_etapes == 3
    assert decision.est_react
    assert decision.besoins == {"admission", "tarifs"}


@pytest.mark.parametrize("workflow", [WorkflowId.CLARIFICATION, WorkflowId.HORS_SUJET])
def test_aucune_etape_sans_outil(workflow):
    assert workflow not in WORKFLOWS_AVEC_OUTILS
    assert decider_execution(_route(workflow), COMPOSEE).max_etapes == 0


def test_demarche_toujours_une_seule_etape():
    """Admission : jamais de boucle à plusieurs étapes, même pour une question composée."""
    assert decider_execution(_route(WorkflowId.ADMISSION), COMPOSEE).max_etapes == 1


def test_rag_insuffisant_passe_en_react():
    decision = decider_execution(_route(WorkflowId.RAG), "Le règlement des absences ?",
                                 rag_insuffisant=True, max_etapes_react=3)

    assert decision.max_etapes == 3


def test_react_desactive_une_etape():
    assert decider_execution(_route(WorkflowId.RAG), COMPOSEE, react_actif=False).max_etapes == 1


def test_besoins_fournis_par_le_detecteur():
    decision = decider_execution(_route(WorkflowId.RAG), "condtions et frais",
                                 besoins=frozenset({"admission", "tarifs"}))

    assert decision.est_react


def test_max_etapes_invalide():
    with pytest.raises(ValueError):
        decider_execution(_route(WorkflowId.RAG), SIMPLE, max_etapes_react=0)
