"""SA-65 : quand un outil renvoie les données officielles, la réponse s'en tient à elles.

- le résumé général du catalogue (tous tarifs et conditions) n'est plus ajouté au prompt ;
- une consigne demande de répondre seulement à la question posée ;
- la mention « pas de source officielle fiable » n'est pas ajoutée à une réponse
  fondée sur les données officielles d'un outil.
"""
from types import SimpleNamespace

import pytest

from app.agents.orchestrator import OrchestrationResult
from app.agents.react import ReActEtape, ReActResultat
from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    Intent,
    IntentResult,
    RouteDecision,
    WorkflowId,
)
from app.agents.selector.schemas import ToolPlan
from app.agents.supervisor import SupervisionResult
from app.agents.tools.base import SourceRef, ToolResult
from app.api.v1.endpoints import chat as chat_endpoint
from app.services import chat_service
from app.services.llm_service import LLMReponse

CATALOGUE = "- [IIT] Licence en Informatique\n  Tarif : 4800.00 TND"


def _trace(orchestration):
    """Résultat de la boucle unique équivalent à une orchestration à une étape."""
    if orchestration is None:
        return None
    if orchestration.plan.decision == "clarification":
        return ReActResultat(clarification=orchestration.plan, raison_arret="clarification")
    if orchestration.plan.decision != "outil":
        return ReActResultat()
    return ReActResultat(etapes=[ReActEtape(1, orchestration.plan, orchestration.resultat)])


def _supervision():
    return SupervisionResult(
        intent=IntentResult(intent=Intent.QUESTION_PROGRAMME, confidence=0.99),
        dossier=DossierSnapshot(etape=EtapeDossier.PROFIL_OK),
        decision=RouteDecision(workflow=WorkflowId.RAG, raison="question_programme"),
    )


def _orchestration_ok():
    return OrchestrationResult(
        plan=ToolPlan(decision="outil", outil="lister_formations", arguments={"recherche": "informatique"}),
        resultat=ToolResult.ok(
            "lister_formations",
            {"formations": [{"id": 1, "nom": "Licence en Informatique"}], "nombre": 1},
            [SourceRef(type="formation", id=1, libelle="Licence en Informatique")],
        ),
    )


@pytest.fixture
def pipeline(monkeypatch):
    """Pipeline de chat sans base ni LLM ; renvoie les prompts envoyés au LLM."""
    appels = []

    class FauxSupervisor:
        def __init__(self, db):
            pass

        def traiter(self, question, utilisateur_id=None, memoire=None):
            return _supervision()

    def faux_llm(messages):
        appels.append(messages)
        return LLMReponse(texte="Réponse.", modele="m", finish_reason="stop",
                          tokens_entree=1, tokens_sortie=1, duree_ms=1)

    monkeypatch.setattr(chat_service, "AgentSupervisor", FauxSupervisor)
    monkeypatch.setattr(chat_service, "get_historique", lambda db, conversation: [])
    monkeypatch.setattr(chat_service, "get_memoire", lambda conversation: {})
    monkeypatch.setattr(chat_service, "mettre_a_jour_memoire", lambda *a, **kw: None)
    monkeypatch.setattr(chat_service, "ajouter_message",
                        lambda db, session, conversation, role, contenu, **kw: SimpleNamespace(role=role, contenu=contenu))
    monkeypatch.setattr(chat_service, "construire_contexte_officiel", lambda db, q, **kw: CATALOGUE)
    monkeypatch.setattr(chat_service, "rechercher_passages", lambda db, q, **kw: [])
    monkeypatch.setattr(chat_service.llm_service, "appeler_llm", faux_llm)
    # Ces tests portent sur SA-65 : le RAG correctif a ses propres tests (test_rag_correctif.py).
    monkeypatch.setattr(chat_service.settings, "rag_correctif_actif", False)
    return appels


def _repondre():
    return chat_service.repondre_avec_rag(
        db=object(), conversation=SimpleNamespace(id=1, utilisateur_id=None),
        question="Quelles formations en informatique ?", session=None)


def test_donnees_outil_remplacent_le_resume_du_catalogue(pipeline, monkeypatch):
    monkeypatch.setattr(chat_service, "_executer_boucle", lambda **kw: _trace(_orchestration_ok()))
    _reponse, resultat, _passages = _repondre()
    systeme = pipeline[0][0]["content"]
    assert "Licence en Informatique" in systeme              # données de l'outil
    assert "4800.00 TND" not in systeme                      # pas le résumé avec tous les tarifs
    assert "Réponds uniquement à ce que le candidat demande" in systeme
    assert "TOUTES les formations" in systeme and "spécialités" in systeme   # consigne de présentation
    assert resultat.donnees_officielles is True


@pytest.mark.parametrize("orchestration", [
    None,                                                                      # aucun outil
    OrchestrationResult(plan=ToolPlan(decision="outil", outil="lister_formations", arguments={}),
                        resultat=ToolResult.vide("lister_formations", "Aucune formation.")),
])
def test_sans_donnees_outil_le_catalogue_reste(pipeline, monkeypatch, orchestration):
    monkeypatch.setattr(chat_service, "_executer_boucle", lambda **kw: _trace(orchestration))
    _reponse, resultat, _passages = _repondre()
    systeme = pipeline[0][0]["content"]
    assert "4800.00 TND" in systeme
    assert "Réponds uniquement à ce que le candidat demande" not in systeme
    assert resultat.donnees_officielles is False


def test_pas_de_mention_sans_source_si_donnees_officielles():
    reponse = SimpleNamespace(contenu="La Licence en Informatique dure 3 ans.")
    db = SimpleNamespace(flush=lambda: None)
    chat_endpoint._normaliser_reponse_sans_source(db, reponse, [], donnees_officielles=True)
    assert reponse.contenu == "La Licence en Informatique dure 3 ans."
    chat_endpoint._normaliser_reponse_sans_source(db, reponse, [])            # ancien comportement
    assert chat_endpoint.MESSAGE_SANS_SOURCE_FIABLE in reponse.contenu
    
    


def test_pas_de_mention_sans_source_pour_une_salutation():
    reponse = SimpleNamespace(contenu="Bonjour ! Comment puis-je vous aider ?")
    db = SimpleNamespace(flush=lambda: None)
    chat_endpoint._normaliser_reponse_sans_source(db, reponse, [], source_requise=False)
    assert reponse.contenu == "Bonjour ! Comment puis-je vous aider ?"


@pytest.mark.parametrize("intention, workflow, requise", [
    (Intent.SALUTATION, WorkflowId.CLARIFICATION, False),     # « Bonjour »
    (Intent.HORS_SUJET, WorkflowId.HORS_SUJET, False),
    (Intent.DONNER_INFO_PROFIL, WorkflowId.PROFIL, False),    # l'agent pose une question de profil
    (Intent.INCERTAIN, WorkflowId.CLARIFICATION, True),       # question floue : prudence
    (Intent.QUESTION_PROGRAMME, WorkflowId.RAG, True),        # information officielle
])
def test_source_requise_selon_le_workflow(pipeline, monkeypatch, intention, workflow, requise):
    supervision = SupervisionResult(
        intent=IntentResult(intent=intention, confidence=0.99),
        dossier=DossierSnapshot(etape=EtapeDossier.PROFIL_OK),
        decision=RouteDecision(workflow=workflow, raison="test"),
    )

    class Superviseur:
        def __init__(self, db):
            pass

        def traiter(self, question, utilisateur_id=None, memoire=None):
            return supervision

    monkeypatch.setattr(chat_service, "AgentSupervisor", Superviseur)
    monkeypatch.setattr(chat_service, "_executer_boucle", lambda **kw: _trace(None))
    _reponse, resultat, _passages = _repondre()
    assert resultat.source_requise is requise    