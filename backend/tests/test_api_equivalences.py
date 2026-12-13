"""Tests d'API pour le dossier et les matières d'équivalence candidat (SA-70)."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.deps import get_db, require_candidat
from app.main import app


def test_creer_et_consulter_dossier_equivalence(monkeypatch):
    """Création d'un dossier avec formation ingénieur publiée et consultation par le propriétaire."""
    now = datetime.now(timezone.utc)
    formation = SimpleNamespace(
        id=1,
        nom="Cycle Ingénieur Génie Logiciel",
        cycle="Ingénieur",
        statut_publication="publie",
    )
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        diplome_origine="Licence Informatique",
        statut="en_attente",
        decision=None,
        date_creation=now,
    )

    monkeypatch.setattr(
        "app.services.equivalence_service._verifier_formation_eligible",
        lambda db, formation_id: formation,
    )
    monkeypatch.setattr(
        "app.services.equivalence_service.creer_demande_equivalence",
        lambda db, utilisateur, formation_id, diplome_origine: demande,
    )
    monkeypatch.setattr(
        "app.services.equivalence_service.get_demande_candidat_ou_404",
        lambda db, demande_id, utilisateur_id: demande if demande_id == 10 and utilisateur_id == 5 else None,
    )
    monkeypatch.setattr(
        "app.services.equivalence_service.lister_documents_demande",
        lambda db, demande_id: [],
    )
    monkeypatch.setattr(
        "app.services.equivalence_service.lister_matieres_demande",
        lambda db, demande_id: [],
    )

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[require_candidat] = lambda: SimpleNamespace(
        id=5, role="candidat", consentement_rgpd=True
    )

    try:
        client = TestClient(app)
        r_create = client.post(
            "/api/v1/me/equivalences",
            json={"formation_id": 1, "diplome_origine": "Licence Informatique"},
        )
        assert r_create.status_code == 201
        assert r_create.json()["statut"] == "en_attente"

        r_get = client.get("/api/v1/me/equivalences/10")
        assert r_get.status_code == 200
        body = r_get.json()
        assert body["id"] == 10
        assert body["documents"] == []
        assert body["matieres"] == []
    finally:
        app.dependency_overrides.clear()


def test_dossier_autre_candidat_renvoie_404():
    """Un dossier inexistant ou appartenant à un autre candidat doit renvoyer 404."""
    db = MagicMock()
    db.scalar.return_value = None

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_candidat] = lambda: SimpleNamespace(
        id=5, role="candidat", consentement_rgpd=True
    )

    try:
        client = TestClient(app)
        resp = client.get("/api/v1/me/equivalences/999")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_depot_document_sans_consentement_rgpd_refuse(tmp_path, monkeypatch):
    """Le dépôt d'un document est refusé si le candidat n'a pas donné son consentement RGPD."""
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        diplome_origine="Licence Info",
        statut="en_attente",
        decision=None,
        date_creation=datetime.now(timezone.utc),
    )
    monkeypatch.setattr(
        "app.services.equivalence_service.DOSSIER_STOCKAGE_PRIVE",
        tmp_path,
    )

    db = MagicMock()
    db.scalar.return_value = demande
    candidat = SimpleNamespace(id=5, role="candidat", consentement_rgpd=False)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_candidat] = lambda: candidat

    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/me/equivalences/10/documents",
            data={"type_document": "releve"},
            files={"fichier": ("releve.pdf", b"%PDF-1.4 test", "application/pdf")},
        )
        assert resp.status_code in (400, 403)
    finally:
        app.dependency_overrides.clear()


def test_depot_document_valide_et_correction_matiere(tmp_path, monkeypatch):
    """Dépôt DOCX valide (UUID + SHA-256 + extraction) puis correction d'une matière (origine='corrigee')."""
    now = datetime.now(timezone.utc)
    demande = SimpleNamespace(
        id=10,
        utilisateur_id=5,
        formation_id=1,
        diplome_origine="Licence Info",
        statut="en_attente",
        decision=None,
        date_creation=now,
    )
    contenu = b"Programmation orientee objet | 6 ECTS | 48h | 14.5/20"
    empreinte_attendue = hashlib.sha256(contenu).hexdigest()

    monkeypatch.setattr(
        "app.services.equivalence_service.DOSSIER_STOCKAGE_PRIVE",
        tmp_path,
    )
    monkeypatch.setattr(
        "app.services.equivalence_service._extraire_texte_fichier",
        lambda contenu, nom_fichier: (contenu.decode("utf-8"), []),
    )

    stored_docs = []
    stored_matieres = []
    doc_counter = {"v": 0}
    mat_counter = {"v": 0}

    db = MagicMock()

    def _add(obj):
        if getattr(obj, "__tablename__", None) == "document_equivalence":
            doc_counter["v"] += 1
            obj.id = doc_counter["v"]
            obj.date_depot = now
            obj.statut_extraction = getattr(obj, "statut_extraction", "en_attente") or "en_attente"
            obj.message_extraction = getattr(obj, "message_extraction", None)
            stored_docs.append(obj)
        elif getattr(obj, "__tablename__", None) == "matiere_candidat":
            mat_counter["v"] += 1
            obj.id = mat_counter["v"]
            obj.date_maj = now
            obj.origine = getattr(obj, "origine", "extraite") or "extraite"
            obj.confiance = getattr(obj, "confiance", "haute") or "haute"
            stored_matieres.append(obj)

    def _scalar(stmt):
        texte_stmt = str(stmt)
        if "matiere_candidat" in texte_stmt and stored_matieres:
            return stored_matieres[0]
        return demande

    db.add.side_effect = _add
    db.scalar.side_effect = _scalar

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_candidat] = lambda: SimpleNamespace(
        id=5, role="candidat", consentement_rgpd=True
    )

    try:
        client = TestClient(app)
        r_doc = client.post(
            "/api/v1/me/equivalences/10/documents",
            data={"type_document": "releve"},
            files={
                "fichier": (
                    "nom_dangereux_utilisateur.docx",
                    contenu,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert r_doc.status_code == 201, r_doc.text
        doc_data = r_doc.json()["document"]
        assert doc_data["empreinte"] == empreinte_attendue
        assert doc_data["statut_extraction"] == "ok"
        assert len(r_doc.json()["matieres_proposees"]) == 1

        fichiers_disque = list(tmp_path.rglob("*.docx"))
        assert len(fichiers_disque) == 1
        assert fichiers_disque[0].name != "nom_dangereux_utilisateur.docx"

        mat_id = r_doc.json()["matieres_proposees"][0]["id"]
        r_patch = client.patch(
            f"/api/v1/me/equivalences/10/matieres/{mat_id}",
            json={"intitule": "POO Avancée (Java)", "credits": "6.0"},
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["intitule"] == "POO Avancée (Java)"
        assert patched["origine"] == "corrigee"
        assert patched["confiance"] == "haute"
        assert Decimal(str(patched["credits"])) == Decimal("6.0")
    finally:
        app.dependency_overrides.clear()
