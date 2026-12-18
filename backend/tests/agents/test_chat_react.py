"""Branchement du router unique et de la boucle unique d'outils dans le chat."""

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


def _boucle_qui_enregistre(recu, trace=None):
    def fausse_boucle(**kw):
        recu.update(kw)
        return trace
    return fausse_boucle


def test_question_composee_passe_par_la_boucle_react(monkeypatch):
    recu = {}
    trace = ReActResultat(etapes=[
        _etape(1, "consulter_conditions_admission", {"conditions": "bac"}, "condition_admission"),
        _etape(2, "consulter_tarifs", {"frais": "4800 TND"}, "tarif"),
    ], raison_arret="besoins_couverts")
    monkeypatch.setattr(chat_service, "_executer_boucle", _boucle_qui_enregistre(recu, trace))

    contexte, observation, mode = appel(QUESTION_COMPOSEE)

    assert mode == ModeExecution.REACT.value
    assert recu["decision"].besoins == {"admission", "tarifs"}
    assert recu["decision"].max_etapes == chat_service.settings.agent_react_max_etapes
    blocs = [json.loads(b) for b in contexte.split("\n\n")]       # un JSON par outil
    assert [b["outil"] for b in blocs] == ["consulter_conditions_admission", "consulter_tarifs"]
    assert observation is None


def test_question_simple_une_seule_etape(monkeypatch):
    recu = {}
    monkeypatch.setattr(chat_service, "_executer_boucle", _boucle_qui_enregistre(recu))

    assert appel(QUESTION_SIMPLE) == (None, None, ModeExecution.DIRECT.value)
    assert recu["decision"].max_etapes == 1


def test_react_desactive_par_configuration(monkeypatch):
    recu = {}
    monkeypatch.setattr(chat_service.settings, "agent_react_actif", False)
    monkeypatch.setattr(chat_service, "_executer_boucle", _boucle_qui_enregistre(recu))

    assert appel(QUESTION_COMPOSEE)[2] == ModeExecution.DIRECT.value
    assert recu["decision"].max_etapes == 1


def test_admission_jamais_en_react(monkeypatch):
    recu = {}
    monkeypatch.setattr(chat_service, "_executer_boucle", _boucle_qui_enregistre(recu))

    assert appel(QUESTION_COMPOSEE, WorkflowId.ADMISSION)[2] == ModeExecution.DIRECT.value
    assert recu["decision"].max_etapes == 1


def test_aucune_etape_sans_outil(monkeypatch):
    """Clarification ou hors sujet : la boucle reçoit 0 étape et ne fait rien."""
    recu = {}
    monkeypatch.setattr(chat_service, "_executer_boucle", _boucle_qui_enregistre(recu))

    assert appel(QUESTION_SIMPLE, WorkflowId.CLARIFICATION) == (None, None, ModeExecution.DIRECT.value)
    assert recu["decision"].max_etapes == 0


def test_clarification_react_devient_une_observation():
    question = ToolPlan(decision="clarification", raison="t", question_clarification="Quelle formation ?")
    contexte, observation = chat_service.preparer_contextes_react(
        ReActResultat(clarification=question, raison_arret="clarification"))
    assert contexte is None and "Quelle formation ?" in observation