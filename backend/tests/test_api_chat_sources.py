"""Tests d'API pour la réponse chat avec sources et absence de source fiable (SA-55)."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.deps import get_current_session, get_db, require_candidat
from app.main import app


def _fake_message(contenu: str, msg_id: int = 1):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=msg_id,
        role="assistant",
        contenu=contenu,
        langue="fr",
        date_creation=now,
        date_expiration=None,
    )


def _fake_llm_res(texte: str):
    return SimpleNamespace(
        texte=texte,
        modele="qwen2.5:7b",
        duree_ms=120,
        tronquee=False,
    )


def test_chat_visiteur_retourne_sources_fiables(monkeypatch):
    """Lorsque des passages sont retrouvés, l'API renvoie les sources et source_fiable_trouvee=True."""
    passages = [
        SimpleNamespace(
            texte="Admission sur dossier.",
            score=0.91,
            source={
                "document_id": 12,
                "titre_document": "Guide Admission",
                "type_document": "brochure",
                "version_id": 3,
                "numero_version": 2,
                "nom_fichier": "guide_v2.pdf",
                "page_debut": 5,
                "page_fin": 6,
                "section": "Conditions > Admission",
                "citation": "Guide Admission (guide_v2.pdf, version 2), p. 5-6, Conditions > Admission",
            },
        )
    ]

    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.get_conversation_de_session",
        lambda db, sess, cid: SimpleNamespace(id=cid),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.repondre_avec_rag",
        lambda db, conv, q, langue, sess: (
            _fake_message("L'admission se fait sur dossier selon le Guide Admission."),
            _fake_llm_res("L'admission se fait sur dossier selon le Guide Admission."),
            passages,
        ),
    )

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_session] = lambda: SimpleNamespace(id=99)

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/conversations/1/chat",
            json={"contenu": "Quelles sont les modalités d'admission ?", "langue": "fr"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["source_fiable_trouvee"] is True
    assert len(body["sources"]) == 1
    assert body["sources"][0]["document_id"] == 12
    assert body["sources"][0]["titre_document"] == "Guide Admission"
    assert body["sources"][0]["score"] == 0.91


def test_chat_visiteur_sans_source_fiable(monkeypatch):
    """Sans passage fiable, sources est vide, source_fiable_trouvee vaut False et la réponse est explicite."""
    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.get_conversation_de_session",
        lambda db, sess, cid: SimpleNamespace(id=cid),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.repondre_avec_rag",
        lambda db, conv, q, langue, sess: (
            _fake_message("Réponse générale d'orientation."),
            _fake_llm_res("Réponse générale d'orientation."),
            [],
        ),
    )

    db = MagicMock()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_session] = lambda: SimpleNamespace(id=99)

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/conversations/1/chat",
            json={"contenu": "Quelle est la bourse de logement ?", "langue": "fr"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["source_fiable_trouvee"] is False
    assert body["sources"] == []
    assert "source officielle fiable" in body["reponse"]["contenu"]


def test_chat_candidat_retourne_sources(monkeypatch):
    """La route candidat /me/conversations/{id}/chat renvoie également les sources."""
    passages = [
        SimpleNamespace(
            texte="Frais annuels indiqués dans la brochure.",
            score=0.84,
            source={
                "document_id": 7,
                "titre_document": "Brochure Tarifs",
                "type_document": "tarifs",
                "version_id": 2,
                "numero_version": 1,
                "nom_fichier": "tarifs.pdf",
                "page_debut": 1,
                "page_fin": 1,
                "section": "Scolarité",
                "citation": "Brochure Tarifs (tarifs.pdf, version 1), p. 1",
            },
        )
    ]

    db = MagicMock()
    db.scalar.return_value = SimpleNamespace(id=4, utilisateur_id=10)

    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.verifier_quota_candidat",
        lambda db, uid: None,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.chat.repondre_avec_rag",
        lambda db, conv, q, langue, sess: (
            _fake_message("Consultez la Brochure Tarifs."),
            _fake_llm_res("Consultez la Brochure Tarifs."),
            passages,
        ),
    )

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_candidat] = lambda: SimpleNamespace(id=10, role="candidat")

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/me/conversations/4/chat",
            json={"contenu": "Quels sont les tarifs ?", "langue": "fr"},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["source_fiable_trouvee"] is True
    assert len(body["sources"]) == 1
    assert body["sources"][0]["titre_document"] == "Brochure Tarifs"