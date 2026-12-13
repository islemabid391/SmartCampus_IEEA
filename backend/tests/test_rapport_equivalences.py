"""Tests d'API pour le rapport d'équivalence et la décision humaine (SA-72)."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db, require_candidat
from app.main import app


def _make_rapport(statut="a_examiner", version=1, decide_par_id=None, commentaire=None):
    return SimpleNamespace(
        id=100 + version,
        demande_id=10,
        version=version,
        formation_cible_id=1,
        taux_indicatif=Decimal("75.00"),
        methode="embeddings_et_lexical",
        avertissements=[],
        statut=statut,
        decide_par_id=decide_par_id,
        date_decision=datetime.now(timezone.utc) if decide_par_id else None,
        commentaire_decision=commentaire,
        date_generation=datetime.now(timezone.utc),
    )


def test_generation_rapport_et_mention_indicative(monkeypatch):
    """Génère le rapport (a_examiner), passe le dossier en_cours et affiche la mention indicative."""
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        diplome_origine="Licence Info",
        statut="en_cours",
        decision=None,
        date_creation=datetime.now(timezone.utc),
    )
    rapport = _make_rapport(statut="a_examiner", version=1)

    monkeypatch.setattr(
        "app.services.equivalence_service.get_demande_candidat_ou_404",
        lambda db, demande_id, utilisateur_id: demande,
    )
    monkeypatch.setattr(
        "app.services.rapport_service.generer_rapport",
        lambda db, demande_id: (rapport, []),
    )
    monkeypatch.setattr(
        "app.services.rapport_service.consulter_dernier_rapport",
        lambda db, demande_id: (rapport, []),
    )

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[require_candidat] = lambda: SimpleNamespace(
        id=5, role="candidat", etablissement_id=None, actif=True
    )

    try:
        client = TestClient(app)
        r_gen = client.post("/api/v1/me/equivalences/10/analyse")
        assert r_gen.status_code == 201, r_gen.text
        assert r_gen.json()["statut"] == "a_examiner"
        assert "indicative" in r_gen.json()["mention_legale"].lower()

        r_get = client.get("/api/v1/me/equivalences/10/rapport")
        assert r_get.status_code == 200
        assert "indicative" in r_get.json()["mention_legale"].lower()
    finally:
        app.dependency_overrides.clear()


def test_role_candidat_refuse_sur_decision():
    """Un candidat ne peut pas valider ou refuser un rapport d'équivalence (403)."""
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=5, role="candidat", etablissement_id=None, actif=True
    )

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/responsable/equivalences/10/decision",
            json={"decision": "valide", "commentaire": "Tentative non autorisée"},
        )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_decision_valide_synchronise_acceptee_et_double_decision_409(monkeypatch):
    """Validation -> statut 'valide' et dossier 'acceptee' ; seconde décision -> 409."""
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        statut="en_cours",
        decision=None,
    )
    etat = {"statut": "a_examiner"}

    def _decider(db, demande_id, responsable, decision, commentaire=None):
        if etat["statut"] != "a_examiner":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Décision déjà prise.",
            )
        etat["statut"] = decision
        demande.statut = "acceptee" if decision == "valide" else "refusee"
        demande.decision = decision
        return _make_rapport(
            statut=decision,
            version=1,
            decide_par_id=responsable.id,
            commentaire=commentaire,
        ), []

    monkeypatch.setattr("app.services.rapport_service.decider_rapport", _decider)

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=99, role="responsable", etablissement_id=1, actif=True
    )

    try:
        client = TestClient(app)
        r1 = client.post(
            "/api/v1/responsable/equivalences/10/decision",
            json={"decision": "valide", "commentaire": "Conforme"},
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["statut"] == "valide"
        assert r1.json()["decide_par_id"] == 99
        assert demande.statut == "acceptee"

        r2 = client.post(
            "/api/v1/responsable/equivalences/10/decision",
            json={"decision": "refuse", "commentaire": "Doublon"},
        )
        assert r2.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_decision_refuse_synchronise_refusee(monkeypatch):
    """Refus -> statut 'refuse' et dossier synchronisé en 'refusee'."""
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        statut="en_cours",
        decision=None,
    )

    def _refuser(db, demande_id, responsable, decision, commentaire=None):
        demande.statut = "refusee"
        demande.decision = decision
        return _make_rapport(
            statut="refuse",
            version=1,
            decide_par_id=responsable.id,
            commentaire=commentaire,
        ), []

    monkeypatch.setattr("app.services.rapport_service.decider_rapport", _refuser)

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=99, role="responsable", etablissement_id=1, actif=True
    )

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/responsable/equivalences/10/decision",
            json={"decision": "refuse", "commentaire": "Insuffisant"},
        )
        assert resp.status_code == 200
        assert resp.json()["statut"] == "refuse"
        assert demande.statut == "refusee"
    finally:
        app.dependency_overrides.clear()
