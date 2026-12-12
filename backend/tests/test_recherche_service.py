"""Tests unitaires pour le service de recherche vectorielle (SA-53)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.config import settings
from app.services import recherche_service


def _make_row(
    *,
    chunk_id: int,
    texte: str,
    distance: float,
    titre: str = "Guide officiel",
    statut_publication: str = "publie",
    statut_doc: str = "actif",
    formation_statut_publication: str | None = "publie",
    est_courante: bool = True,
    etablissement_id: int = 1,
    formation_id: int | None = 10,
    type_document: str = "brochure",
    modele_embedding: str | None = None,
    version_id: int = 100,
    numero_version: int = 1,
    nom_fichier: str = "guide.pdf",
):
    """Construit une ligne simulée (ChunkDocument, VersionDocument, Document, distance)."""
    chunk = SimpleNamespace(
        id=chunk_id,
        version_id=version_id,
        ordre=chunk_id,
        numero_page=1,
        numero_page_fin=1,
        chemin_titres=["Admission"],
        texte=texte,
        nb_caracteres=len(texte),
        modele_embedding=modele_embedding or settings.embedding_model,
        embedding=[0.1] * settings.embedding_dimension,
    )
    version = SimpleNamespace(
        id=version_id,
        document_id=chunk_id * 10,
        numero_version=numero_version,
        nom_fichier=nom_fichier,
        est_courante=est_courante,
    )
    document = SimpleNamespace(
        id=chunk_id * 10,
        etablissement_id=etablissement_id,
        formation_id=formation_id,
        titre=titre,
        type_document=type_document,
        statut=statut_doc,
        statut_publication=statut_publication,
    )
    return chunk, version, document, distance, formation_statut_publication


def _fake_db_with_rows(rows: list[tuple]):
    """Simule une Session SQLAlchemy filtrant les lignes selon les critères SQL."""
    db = MagicMock()

    def _execute(stmt):
        # Laisse passer SET LOCAL hnsw.ef_search sans erreur
        if getattr(stmt, "text", None) and "hnsw.ef_search" in str(stmt.text):
            return MagicMock()

        filtered = []
        for chunk, version, document, dist, form_pub in rows:
            if document.statut_publication != "publie":
                continue
            if document.statut != "actif":
                continue
            if document.formation_id is not None and form_pub != "publie":
                continue
            if not version.est_courante:
                continue
            if chunk.embedding is None:
                continue
            if chunk.modele_embedding != settings.embedding_model:
                continue
            filtered.append((chunk, version, document, dist))

        filtered.sort(key=lambda item: item[3])
        res = MagicMock()
        res.all.return_value = filtered
        return res

    db.execute.side_effect = _execute
    db.scalar.return_value = 1
    return db


def test_question_vide_retourne_liste_vide(monkeypatch):
    """Une question vide ou composée d'espaces retourne [] sans appeler les embeddings."""
    appel_embedding = MagicMock()
    monkeypatch.setattr(recherche_service, "generer_embeddings", appel_embedding)
    db = MagicMock()

    assert recherche_service.rechercher_passages(db, "   ") == []
    appel_embedding.assert_not_called()


def test_filtre_documents_publies_autorises_et_version_courante(monkeypatch):
    """Seuls les documents publiés/actifs, version courante et modèle actif sont conservés."""
    monkeypatch.setattr(
        recherche_service,
        "generer_embeddings",
        lambda textes, client=None: [[0.5] * settings.embedding_dimension],
    )

    rows = [
        _make_row(
            chunk_id=1,
            texte="Conditions d'admission en cycle ingénieur.",
            distance=0.12,
            titre="Brochure officielle",
            statut_publication="publie",
            est_courante=True,
        ),
        _make_row(
            chunk_id=2,
            texte="Brouillon non publié à exclure.",
            distance=0.05,
            titre="Brouillon",
            statut_publication="brouillon",
            est_courante=True,
        ),
        _make_row(
            chunk_id=3,
            texte="Document archivé à exclure.",
            distance=0.08,
            titre="Archivé",
            statut_publication="archive",
            est_courante=True,
        ),
        _make_row(
            chunk_id=4,
            texte="Ancienne version à exclure.",
            distance=0.10,
            titre="Ancienne version",
            statut_publication="publie",
            est_courante=False,
            numero_version=1,
        ),
        _make_row(
            chunk_id=5,
            texte="Formation associée non publiée à exclure.",
            distance=0.09,
            titre="Formation brouillon",
            statut_publication="publie",
            formation_statut_publication="brouillon",
            est_courante=True,
        ),
    ]

    db = _fake_db_with_rows(rows)
    resultats = recherche_service.rechercher_passages(
        db, "Quelles sont les conditions d'admission ?", k=5, score_min=0.0
    )

    assert len(resultats) == 1
    assert resultats[0].texte == "Conditions d'admission en cycle ingénieur."
    assert resultats[0].score == 0.88
    assert resultats[0].source["titre_document"] == "Brochure officielle"


def test_deduplique_passages_identiques_et_garde_meilleur_score(monkeypatch):
    """Les passages en double (casse/espaces différents) sont dédupliqués avec le meilleur score."""
    monkeypatch.setattr(
        recherche_service,
        "generer_embeddings",
        lambda textes, client=None: [[0.5] * settings.embedding_dimension],
    )

    rows = [
        _make_row(
            chunk_id=11,
            texte="Les   frais   de scolarité sont payables par semestre.",
            distance=0.15,
            titre="Tarifs v2",
        ),
        _make_row(
            chunk_id=12,
            texte="les frais de scolarité sont payables par semestre.",
            distance=0.30,
            titre="Tarifs v2 doublon",
        ),
        _make_row(
            chunk_id=13,
            texte="La rentrée universitaire débute en septembre.",
            distance=0.22,
            titre="Calendrier",
        ),
    ]

    db = _fake_db_with_rows(rows)
    resultats = recherche_service.rechercher_passages(
        db, "frais de scolarité", k=2, score_min=0.0
    )

    assert len(resultats) == 2
    assert resultats[0].score == 0.85
    assert "payables par semestre" in resultats[0].texte
    assert resultats[1].score == 0.78
    assert "septembre" in resultats[1].texte


def test_respecte_seuil_score_min(monkeypatch):
    """Les passages sous score_min sont écartés."""
    monkeypatch.setattr(
        recherche_service,
        "generer_embeddings",
        lambda textes, client=None: [[0.5] * settings.embedding_dimension],
    )

    rows = [
        _make_row(chunk_id=21, texte="Passage très pertinent.", distance=0.10),
        _make_row(chunk_id=22, texte="Passage peu pertinent.", distance=0.75),
    ]

    db = _fake_db_with_rows(rows)
    resultats = recherche_service.rechercher_passages(
        db, "question test", k=5, score_min=0.5
    )

    assert len(resultats) == 1
    assert resultats[0].texte == "Passage très pertinent."