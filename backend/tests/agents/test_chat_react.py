"""Branchement du router niveau 2 et de la boucle ReAct dans le chat (étape 3)."""

import json
from types import SimpleNamespace

from app.agents.mode_router import ModeExecution
from app.agents.react import ReActEtape, ReActResultat
from app.agents.router import RouteDecision, WorkflowId
from app.agents.selector.schemas import ToolPlan
from app.agents.tools.base import SourceRef, ToolResult
from app.services import chat_service

QUESTION_COMPOSEE = "Les conditions d'admission et les frais de la licence informatique ?"
QUESTION_SIMPLE = "Combien coûte la licence informatique ?"


def supervision(workflow=WorkflowId.RAG):
    return SimpleNamespace(decision=RouteDecision(workflow, "test"))


def appel(question, workflow=WorkflowId.RAG):
    return chat_service.executer_agent(
        question=question, db=None, conversation=SimpleNamespace(id=1, utilisateur_id=None),
        session=None, supervision=supervision(workflow))


def _etape(numero, outil, donnees, source_type):
    return ReActEtape(
        numero,
        ToolPlan(decision="outil", outil=outil, arguments={"formation": "licence"}, raison="t"),
        ToolResult.ok(outil, donnees, [SourceRef(type=source_type, id=numero)]),
    )


def test_question_composee_passe_par_la_boucle_react(monkeypatch):
    recu = {}

    def faux_react(**kw):
        recu.update(kw)
        return ReActResultat(etapes=[
            _etape(1, "consulter_conditions_admission", {"conditions": "bac"}, "condition_admission"),
            _etape(2, "consulter_tarifs", {"frais": "4800 TND"}, "tarif"),
        ], raison_arret="besoins_couverts")

    monkeypatch.setattr(chat_service, "_executer_react", faux_react)
    monkeypatch.setattr(chat_service, "_executer_orchestration",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("mode direct appelé")))

    contexte, observation, mode = appel(QUESTION_COMPOSEE)

    assert mode == ModeExecution.REACT.value
    assert recu["besoins"] == {"admission", "tarifs"}
    blocs = [json.loads(b) for b in contexte.split("\n\n")]       # un JSON par outil
    assert [b["outil"] for b in blocs] == ["consulter_conditions_admission", "consulter_tarifs"]
    assert observation is None


def test_question_simple_reste_en_mode_direct(monkeypatch):
    monkeypatch.setattr(chat_service, "_executer_react",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("ReAct appelé")))
    monkeypatch.setattr(chat_service, "_executer_orchestration", lambda **kw: None)

    assert appel(QUESTION_SIMPLE) == (None, None, ModeExecution.DIRECT.value)


def test_react_desactive_par_configuration(monkeypatch):
    monkeypatch.setattr(chat_service.settings, "agent_react_actif", False)
    monkeypatch.setattr(chat_service, "_executer_react",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("ReAct appelé")))
    monkeypatch.setattr(chat_service, "_executer_orchestration", lambda **kw: None)

    assert appel(QUESTION_COMPOSEE)[2] == ModeExecution.DIRECT.value


def test_admission_jamais_en_react(monkeypatch):
    monkeypatch.setattr(chat_service, "_executer_react",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("ReAct appelé")))
    monkeypatch.setattr(chat_service, "_executer_orchestration", lambda **kw: None)

    assert appel(QUESTION_COMPOSEE, WorkflowId.ADMISSION)[2] == ModeExecution.DIRECT.value


def test_clarification_react_devient_une_observation():
    question = ToolPlan(decision="clarification", raison="t", question_clarification="Quelle formation ?")
    contexte, observation = chat_service.preparer_contextes_react(
        ReActResultat(clarification=question, raison_arret="clarification"))
    assert contexte is None and "Quelle formation ?" in observation