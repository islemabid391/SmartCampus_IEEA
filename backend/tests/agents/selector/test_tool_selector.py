
import json
from types import SimpleNamespace
from app.services.llm_service import LLMTimeout
import pytest

from app.agents.selector.selector import (
    SelectionInvalide,
    ToolSelector,
)
from app.agents.tools.builtin import ROLE_VISITEUR, WF_RAG, construire_registre


@pytest.fixture
def selector():
    return ToolSelector(construire_registre())


# def simuler_llm(monkeypatch, contenu):
#     """Remplace l'appel réel au LLM par une réponse simulée."""
#     def faux_appel(messages):
#         return SimpleNamespace(texte=contenu)

#     monkeypatch.setattr(
#         "app.agents.selector.selector.llm_service.appeler_llm",
#         faux_appel,
#     )

def simuler_llm(monkeypatch, contenu):
    """Remplace l'appel réel au LLM par une réponse simulée."""

    def faux_appel(messages, **kwargs):
        return SimpleNamespace(
            texte=contenu,
            tronquee=False,
        )

    monkeypatch.setattr(
        "app.agents.selector.selector.llm_service.appeler_llm",
        faux_appel,
    )


def test_selection_outil_valide(selector, monkeypatch):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "outil",
            "outil": "consulter_tarifs",
            "arguments": {"formation": "informatique"},
            "raison": "Le candidat demande les tarifs.",
            "question_clarification": None,
        }),
    )

    plan = selector.selectionner(
       question="9adeh les frais pour informatique ?",
        role=ROLE_VISITEUR,
        workflow=WF_RAG,
    )

    assert plan.decision == "outil"
    assert plan.outil == "consulter_tarifs"
    assert plan.arguments == {"formation": "informatique"}


def test_outil_inexistant_refuse(selector, monkeypatch):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "outil",
            "outil": "outil_inexistant",
            "arguments": {},
            "raison": "Test outil inconnu.",
            "question_clarification": None,
        }),
    )

    with pytest.raises(SelectionInvalide, match="Outil inconnu"):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role=ROLE_VISITEUR,
            workflow=WF_RAG,
        )


def test_outil_non_autorise_refuse(selector, monkeypatch):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "outil",
            "outil": "consulter_tarifs",
            "arguments": {"formation": "informatique"},
            "raison": "Test permission.",
            "question_clarification": None,
        }),
    )

    with pytest.raises(SelectionInvalide, match="non autorisé"):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role="admin",
            workflow=WF_RAG,
        )


def test_arguments_invalides_refuses(selector, monkeypatch):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "outil",
            "outil": "consulter_tarifs",
            "arguments": {
                "formation": "informatique",
                "candidat_id": 123,
            },
            "raison": "Test arguments invalides.",
            "question_clarification": None,
        }),
    )

    with pytest.raises(
        SelectionInvalide,
        match="arguments de l'outil sont invalides",
    ):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role=ROLE_VISITEUR,
            workflow=WF_RAG,
        )


def test_json_invalide_refuse(selector, monkeypatch):
    simuler_llm(monkeypatch, "Ce texte n'est pas du JSON valide.")

    with pytest.raises(SelectionInvalide, match="JSON invalide"):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role=ROLE_VISITEUR,
            workflow=WF_RAG,
        )


def test_question_vide_ne_declenche_pas_le_llm(selector, monkeypatch):
    def appel_interdit(messages):
        pytest.fail("Le LLM ne doit pas être appelé pour une question vide.")

    monkeypatch.setattr(
        "app.agents.selector.selector.llm_service.appeler_llm",
        appel_interdit,
    )

    plan = selector.selectionner(
        question="   ",
        role=ROLE_VISITEUR,
        workflow=WF_RAG,
    )

    assert plan.decision == "clarification"
    assert plan.question_clarification
def test_decision_aucun_retournee_par_llm(selector, monkeypatch):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "aucun",
            "outil": None,
            "arguments": {},
            "raison": "Aucun outil métier nécessaire.",
            "question_clarification": None,
        }),
    )

    plan = selector.selectionner(
        question="Question non reconnue par les règles",
        role=ROLE_VISITEUR,
        workflow=WF_RAG,
    )

    assert plan.decision == "aucun"
    assert plan.outil is None


def test_decision_clarification_retournee_par_llm(
    selector,
    monkeypatch,
):
    simuler_llm(
        monkeypatch,
        json.dumps({
            "decision": "clarification",
            "outil": None,
            "arguments": {},
            "raison": "La formation n'est pas précisée.",
            "question_clarification": "Quelle formation vous intéresse ?",
        }),
    )

    plan = selector.selectionner(
        question="Question non reconnue par les règles",
        role=ROLE_VISITEUR,
        workflow=WF_RAG,
    )

    assert plan.decision == "clarification"
    assert plan.question_clarification


def test_erreur_llm_propagee(selector, monkeypatch):
    def appel_en_erreur(messages, **kwargs):
        raise LLMTimeout("Timeout simulé.")

    monkeypatch.setattr(
        "app.agents.selector.selector.llm_service.appeler_llm",
        appel_en_erreur,
    )

    with pytest.raises(LLMTimeout):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role=ROLE_VISITEUR,
            workflow=WF_RAG,
        )


def test_reponse_llm_tronquee_refusee(selector, monkeypatch):
    reponse = SimpleNamespace(
        texte='{"decision": "aucun"',
        tronquee=True,
    )

    monkeypatch.setattr(
        "app.agents.selector.selector.llm_service.appeler_llm",
        lambda messages, **kwargs: reponse,
    )

    with pytest.raises(
        SelectionInvalide,
        match="réponse du LLM est tronquée",
    ):
        selector.selectionner(
            question="Question non reconnue par les règles",
            role=ROLE_VISITEUR,
            workflow=WF_RAG,
        )