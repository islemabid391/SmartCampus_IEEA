"""Tests unitaires pour l'injection du contexte RAG dans le LLM (SA-54)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services import chat_service
from app.services.contexte_service import formater_passages_officiels
from app.services.embedding_service import EmbeddingError
from app.services.recherche_service import PassageTrouve


def test_formater_passages_officiels_inclut_sources_et_scores():
    """formater_passages_officiels formate les extraits avec leurs références exactes."""
    passages = [
        PassageTrouve(
            texte="Les   frais   sont réglés chaque semestre.",
            score=0.92,
            source={
                "chunk_id": 10,
                "document_id": 2,
                "titre_document": "Règlement des études",
                "citation": "Règlement des études (reglement.pdf, version 1), p. 3",
            },
        )
    ]

    rendu = formater_passages_officiels(passages)

    assert "Extraits des documents officiels publiés" in rendu
    assert "Règlement des études (reglement.pdf, version 1), p. 3" in rendu
    assert "0.92" in rendu
    assert "Les frais sont réglés chaque semestre." in rendu


def test_construire_messages_injecte_passages_et_consigne_stricte():
    """Le prompt système contient les passages retrouvés, leurs sources et la règle d'ancrage."""
    historique = [
        SimpleNamespace(role="user", contenu="Je veux faire génie informatique."),
        SimpleNamespace(role="assistant", contenu="Très bien, quel est votre bac ?"),
    ]
    memoire = {"section_bac": "Informatique"}
    contexte = (
        "## Extraits des documents officiels publiés (sources vérifiées)\n\n"
        "[Source 1 : Règlement IIT (reglement.pdf, version 1), p. 4 | pertinence : 0.91]\n"
        "Les frais annuels du cycle ingénieur s'élèvent à 6500 TND."
    )

    messages = chat_service.construire_messages(
        question="Quels sont les frais ?",
        historique=historique,
        memoire=memoire,
        contexte_officiel=contexte,
    )

    assert messages[0]["role"] == "system"
    system_prompt = messages[0]["content"]
    assert "CONTEXTE OFFICIEL" in system_prompt
    assert "réponds uniquement à partir des informations vérifiées" in system_prompt
    assert "Règlement IIT (reglement.pdf, version 1), p. 4" in system_prompt
    assert "6500 TND" in system_prompt
    assert "Section du bac : Informatique" in system_prompt
    assert messages[-1] == {"role": "user", "content": "Quels sont les frais ?"}


def test_construire_messages_sans_contexte_indique_absence_de_source():
    """Sans passage ni catalogue, le prompt indique explicitement qu'aucune source n'est vérifiée."""
    messages = chat_service.construire_messages(
        question="Avez-vous une bourse spéciale ?",
        historique=[],
        memoire={},
        contexte_officiel="",
    )

    assert "Aucune source officielle trouvée" in messages[0]["content"]


def test_repondre_avec_rag_transmet_passages_au_llm(monkeypatch):
    """repondre_avec_rag récupère les passages et les envoie dans le contexte LLM."""
    passages_simules = [
        PassageTrouve(
            texte="Admission sur étude de dossier pour les titulaires d'un bac scientifique.",
            score=0.89,
            source={
                "chunk_id": 1,
                "document_id": 5,
                "titre_document": "Guide Admission IIT",
                "citation": "Guide Admission IIT (guide.pdf, version 2), p. 2",
            },
        )
    ]

    monkeypatch.setattr(
        chat_service, "construire_contexte_officiel", lambda db, q, max_chars=2400: ""
    )
    monkeypatch.setattr(
        chat_service, "rechercher_passages", lambda db, q: passages_simules
    )
    monkeypatch.setattr(
        chat_service,
        "get_historique",
        lambda db, conv: [SimpleNamespace(role="user", contenu="Admission IIT")],
    )
    monkeypatch.setattr(chat_service, "get_memoire", lambda conv: {})
    monkeypatch.setattr(
        chat_service,
        "ajouter_message",
        lambda db, sess, conv, role, contenu, langue=None: SimpleNamespace(
            role=role, contenu=contenu
        ),
    )
    monkeypatch.setattr(chat_service, "mettre_a_jour_memoire", lambda *a, **kw: None)

    messages_captures = {}

    def fake_llm(messages):
        messages_captures["messages"] = messages
        return SimpleNamespace(
            texte="Selon le Guide Admission IIT, l'admission se fait sur dossier."
        )

    monkeypatch.setattr(chat_service.llm_service, "appeler_llm", fake_llm)

    conv = SimpleNamespace(id=1, memoire={})
    reponse, _res, passages = chat_service.repondre_avec_rag(
        MagicMock(), conv, "Comment se fait l'admission ?"
    )

    assert len(passages) == 1
    assert "Guide Admission IIT" in messages_captures["messages"][0]["content"]
    assert "Admission sur étude de dossier" in messages_captures["messages"][0]["content"]
    assert "Guide Admission IIT" in reponse.contenu


def test_repondre_avec_rag_gere_panne_embedding(monkeypatch):
    """Si le service d'embedding est indisponible, le chat continue sans planter."""
    monkeypatch.setattr(
        chat_service, "construire_contexte_officiel", lambda db, q, max_chars=2400: ""
    )

    def _panne(db, q):
        raise EmbeddingError("Ollama indisponible")

    monkeypatch.setattr(chat_service, "rechercher_passages", _panne)
    monkeypatch.setattr(chat_service, "get_historique", lambda db, conv: [])
    monkeypatch.setattr(chat_service, "get_memoire", lambda conv: {})
    monkeypatch.setattr(
        chat_service,
        "ajouter_message",
        lambda db, sess, conv, role, contenu, langue=None: SimpleNamespace(
            role=role, contenu=contenu
        ),
    )

    monkeypatch.setattr(
        chat_service.llm_service,
        "appeler_llm",
        lambda msgs: SimpleNamespace(texte="Information officielle non disponible."),
    )

    conv = SimpleNamespace(id=1, memoire={})
    reponse, _res, passages = chat_service.repondre_avec_rag(
        MagicMock(), conv, "Question quelconque"
    )

    assert passages == []
    assert reponse.contenu == "Information officielle non disponible."