"""Tests du RAG correctif (architecture §5.5) : évaluer, reformuler, escalader, sinon filtrer."""

from types import SimpleNamespace

import pytest

from app.agents.rag_correctif import evaluer_passages, reformulation_utile
from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    Intent,
    IntentResult,
    RouteDecision,
    WorkflowId,
)
from app.agents.supervisor import SupervisionResult
from app.services import chat_service
from app.services.recherche_service import PassageTrouve


def passage(score, texte="texte"):
    return PassageTrouve(texte=texte, score=score, source={"document_id": 1})


# ----------------------------------------------------------------------------- évaluation

def test_suffisant_si_un_passage_atteint_le_seuil():
    evaluation = evaluer_passages([passage(0.30), passage(0.52)], seuil=0.45)
    assert evaluation.suffisant and evaluation.meilleur_score == 0.52 and evaluation.nb_pertinents == 1


def test_insuffisant_si_tous_les_passages_sont_faibles():
    evaluation = evaluer_passages([passage(0.31), passage(0.44)], seuil=0.45)
    assert not evaluation.suffisant and evaluation.nb_pertinents == 0


def test_insuffisant_sans_passage():
    evaluation = evaluer_passages([], seuil=0.45)
    assert not evaluation.suffisant and evaluation.meilleur_score is None


def test_seuil_invalide():
    with pytest.raises(ValueError):
        evaluer_passages([], seuil=1.5)


@pytest.mark.parametrize("question, reformulation, utile", [
    ("9adech el licence info", "Combien coûte la licence informatique ?", True),
    ("Combien coûte la licence ?", "combien  coûte la licence ?", False),   # identique
    ("Combien coûte la licence ?", None, False),
    ("Combien coûte la licence ?", "   ", False),
])
def test_reformulation_utile(question, reformulation, utile):
    assert reformulation_utile(question, reformulation) is utile


# ----------------------------------------------------------------------------- correction dans le chat

def supervision(reformulation=None):
    return SupervisionResult(
        intent=IntentResult(intent=Intent.QUESTION_PROGRAMME, confidence=0.99,
                            reformulation_fr=reformulation),
        dossier=DossierSnapshot(etape=EtapeDossier.PROFIL_OK),
        decision=RouteDecision(workflow=WorkflowId.RAG, raison="test"),
    )


@pytest.fixture
def chat(monkeypatch):
    """corriger_rag sans base ni LLM : recherches, agent et journal simulés."""
    appels = {"recherches": [], "agent": [], "journal": []}

    def fausse_recherche(db, question, precedents=None, **kw):
        appels["recherches"].append((question, kw))
        reponses = appels.get("reponses_recherche", {})
        passages = reponses.get(question, [])
        if kw.get("score_min") is not None:
            passages = [p for p in passages if p.score >= kw["score_min"]]
        return f"CONTEXTE[{question}]", passages

    def faux_agent(**kw):
        appels["agent"].append(kw)
        return appels.get("reponse_agent", (None, None, "react"))

    monkeypatch.setattr(chat_service, "rechercher_contexte_rag", fausse_recherche)
    monkeypatch.setattr(chat_service, "executer_agent", faux_agent)
    monkeypatch.setattr(chat_service, "journaliser", lambda db, **kw: appels["journal"].append(kw))
    monkeypatch.setattr(chat_service.settings, "rag_seuil_suffisance", 0.45)
    return appels


def corriger(question, passages, reformulation=None):
    return chat_service.corriger_rag(
        db=None, conversation=SimpleNamespace(id=1, utilisateur_id=None), session=None,
        supervision=supervision(reformulation), question=question, precedents=[],
        contexte_rag="CONTEXTE_INITIAL", passages=passages)


def test_rag_suffisant_aucune_correction(chat):
    resultat = corriger("Le règlement des absences ?", [passage(0.7)])
    assert resultat.correction is None
    assert "Extraits des documents officiels publiés" in resultat.contexte_rag
    assert "[Source 1 : Document officiel | pertinence : 0.70]" in resultat.contexte_rag
    assert chat["recherches"] == [] and chat["agent"] == [] and chat["journal"] == []


def test_reformulation_corrige_la_recherche(chat):
    chat["reponses_recherche"] = {"Combien coûte la licence informatique ?": [passage(0.6)]}
    resultat = corriger("9adech el licence info", [passage(0.2)],
                        reformulation="Combien coûte la licence informatique ?")
    assert resultat.correction == "reformulation"
    assert resultat.contexte_rag == "CONTEXTE[Combien coûte la licence informatique ?]"
    assert chat["agent"] == []                                    # pas besoin d'escalader
    assert chat["journal"][0]["statut"] == "reformulation"
    assert chat["journal"][0]["details"]["actions"] == ["reformulation"]


def test_escalade_react_quand_la_reformulation_ne_suffit_pas(chat):
    chat["reponse_agent"] = ('{"outil": "consulter_tarifs"}', None, "react")
    resultat = corriger("frais licence ?", [passage(0.2)], reformulation="Les frais de la licence ?")
    assert resultat.correction == "escalade_react"
    assert resultat.contexte_outil == '{"outil": "consulter_tarifs"}'
    assert chat["agent"][0]["rag_insuffisant"] is True
    # Avec des données officielles : pas de résumé du catalogue, passages filtrés par le seuil.
    derniere = chat["recherches"][-1][1]
    assert derniere["inclure_catalogue"] is False and derniere["score_min"] == 0.45
    assert chat["journal"][0]["details"]["actions"] == ["reformulation", "escalade_react"]


def test_aucune_source_fiable_retire_les_passages_sans_rapport(chat):
    chat["reponses_recherche"] = {"Le règlement des absences ?": [passage(0.3), passage(0.2)]}
    resultat = corriger("Le règlement des absences ?", [passage(0.3), passage(0.2)])
    assert resultat.correction == "aucune_source_fiable"
    assert resultat.passages == []                     # le chat affichera « pas de source fiable »
    assert chat["journal"][0]["statut"] == "aucune_source_fiable"
    assert chat["journal"][0]["details"]["meilleur_score"] == 0.3


def test_panne_de_l_agent_pendant_l_escalade(chat, monkeypatch):
    monkeypatch.setattr(chat_service, "executer_agent",
                        lambda **kw: (_ for _ in ()).throw(RuntimeError("LLM arrêté")))
    resultat = corriger("Le règlement des absences ?", [passage(0.2)])
    assert resultat.correction == "aucune_source_fiable"


# ----------------------------------------------------------------------------- consigne finale

def test_aucune_source_fiable_interdit_les_generalites(monkeypatch):
    """Sans source après correction, le prompt interdit exemples, chiffres et règles « courantes »."""
    from app.services.llm_service import LLMReponse

    prompts = []

    class Superviseur:
        def __init__(self, db):
            pass

        def traiter(self, question, utilisateur_id=None, memoire=None):
            return supervision()

    monkeypatch.setattr(chat_service, "AgentSupervisor", Superviseur)
    monkeypatch.setattr(chat_service, "get_historique", lambda db, conversation: [])
    monkeypatch.setattr(chat_service, "get_memoire", lambda conversation: {})
    monkeypatch.setattr(chat_service, "mettre_a_jour_memoire", lambda *a, **kw: None)
    monkeypatch.setattr(chat_service, "ajouter_message",
                        lambda db, session, conversation, role, contenu, **kw: SimpleNamespace(contenu=contenu))
    monkeypatch.setattr(chat_service, "executer_agent", lambda **kw: (None, None, "direct"))
    monkeypatch.setattr(chat_service, "rechercher_contexte_rag", lambda db, q, precedents=None, **kw: ("", []))
    monkeypatch.setattr(chat_service, "journaliser", lambda db, **kw: None)
    monkeypatch.setattr(chat_service.llm_service, "appeler_llm",
                        lambda messages: prompts.append(messages) or LLMReponse(
                            texte="Information non disponible.", modele="m", finish_reason="stop",
                            tokens_entree=1, tokens_sortie=1, duree_ms=1))

    chat_service.repondre_avec_rag(db=None, conversation=SimpleNamespace(id=1, utilisateur_id=None),
                                   question="Quel est le règlement des absences ?", session=None)

    systeme = prompts[-1][0]["content"]
    assert "AUCUNE SOURCE OFFICIELLE" in systeme and "AUCUN exemple" in systeme
