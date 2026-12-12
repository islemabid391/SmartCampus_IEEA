"""Tests SA-46 : base vectorielle (pgvector), alimentation et recherche filtrée.

Le vrai modèle n'est pas appelé : un faux embedding « sac de mots » donne des vecteurs
proches pour des textes qui partagent des mots, ce qui suffit à tester le classement.
"""
import hashlib
import io
import math
import re

import pytest
from fastapi import UploadFile
from sqlalchemy import select, text

from app.core.config import settings
from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation
from app.models.document import ChunkDocument, TacheSynchronisation, VersionDocument
from app.models.utilisateur import Utilisateur
from app.services import document_service, passage_service, recherche_service
from app.services.embedding_service import EmbeddingError
from app.services.indexation_service import traiter_taches
from app.services.recherche_service import rechercher_passages


def faux_embeddings(textes, http_client=None):
    vecteurs = []
    for t in textes:
        v = [0.0] * settings.embedding_dimension
        for mot in re.findall(r"\w+", t.lower()):
            v[int(hashlib.sha1(mot.encode()).hexdigest(), 16) % len(v)] += 1.0
        norme = math.sqrt(sum(x * x for x in v)) or 1.0
        vecteurs.append([x / norme for x in v])
    return vecteurs


@pytest.fixture(autouse=True)
def sans_vrai_modele(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))
    monkeypatch.setattr(passage_service, "generer_embeddings", faux_embeddings)
    monkeypatch.setattr(recherche_service, "generer_embeddings", faux_embeddings)

@pytest.fixture(autouse=True)
def file_de_taches_vide(db_session):
    """Les tâches déjà présentes dans la base (vrais documents) ne concernent pas les tests :
    on les marque terminées dans la transaction du test, annulée à la fin (base intacte)."""
    db_session.query(TacheSynchronisation).filter(
        TacheSynchronisation.statut.in_(["en_attente", "echec", "en_cours"])
    ).update({TacheSynchronisation.statut: "termine"}, synchronize_session=False)
    db_session.flush()
    
    
def _responsable(db, code):
    etab = db.scalar(select(Etablissement).where(Etablissement.code == code))
    user = Utilisateur(email=f"sa46.{code.lower()}@example.com", mot_de_passe_hash="x", role="responsable",
                       nom="Test", prenom="SA46", etablissement_id=etab.id)
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def iit(db_session):
    return _responsable(db_session, "IIT")


@pytest.fixture
def isb(db_session):
    return _responsable(db_session, "ISB")


def _doc(db, responsable, texte, titre="Doc", type_document="brochure", publier=True, formation_id=None):
    document = document_service.creer_document(
        db, responsable, UploadFile(file=io.BytesIO(texte.encode()), filename="doc.txt"),
        titre, type_document, formation_id=formation_id)
    if publier:
        document_service.publier_document(db, document)
    return document


def _textes(db, question, **filtres):
    return " ".join(p.texte for p in rechercher_passages(db, question, **filtres))


FRAIS = "Les frais de scolarité du cycle préparatoire sont de 5800 TND par an."
BROUILLON = "Projet : les frais de scolarité du cycle préparatoire passeraient à 9999 TND par an."


# ----------------------------------------------------------------------------- schéma

def test_colonne_vector_et_index_hnsw(db_session):
    type_colonne = db_session.scalar(text(
        "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
        "WHERE attrelid = 'chunk_document'::regclass AND attname = 'embedding'"))
    assert type_colonne == f"vector({settings.embedding_dimension})"
    index = db_session.scalar(text(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_chunk_document_embedding_hnsw'"))
    assert "hnsw" in index and "vector_cosine_ops" in index


# ----------------------------------------------------------------------------- visibilité

def test_seul_le_document_publie_est_trouve(db_session, iit):
    _doc(db_session, iit, FRAIS, "Frais")
    brouillon = _doc(db_session, iit, BROUILLON, "Projet", publier=False)
    # même si un brouillon avait des passages en base, il ne doit jamais sortir
    passage_service.generer_passages_version(db_session, document_service.version_courante(db_session, brouillon))
    traiter_taches(db_session)

    resultats = rechercher_passages(db_session, "frais du cycle préparatoire")
    assert resultats and "5800 TND" in resultats[0].texte
    assert all("9999" not in p.texte for p in resultats)
    assert resultats[0].source["titre_document"] == "Frais"
    assert 0 < resultats[0].score <= 1
    assert [p.score for p in resultats] == sorted((p.score for p in resultats), reverse=True)


def test_document_retire_cache_tout_de_suite_puis_passages_supprimes(db_session, iit):
    document = _doc(db_session, iit, "Le rattrapage des examens a lieu en septembre, code 1111.", "Règlement")
    traiter_taches(db_session)
    assert "1111" in _textes(db_session, "rattrapage des examens")

    document_service.retirer_document(db_session, document)
    assert "1111" not in _textes(db_session, "rattrapage des examens")      # avant même la tâche
    bilans = traiter_taches(db_session)
    assert [b.operation for b in bilans] == ["suppression"] and bilans[0].statut == "termine"
    versions = select(VersionDocument.id).where(VersionDocument.document_id == document.id)
    assert db_session.query(ChunkDocument).filter(ChunkDocument.version_id.in_(versions)).count() == 0


def test_seule_la_version_courante_est_trouvee(db_session, iit):
    document = _doc(db_session, iit, "Dépôt des dossiers de licence avant le 1er juillet.", "Calendrier")
    traiter_taches(db_session)
    document_service.ajouter_version(
        db_session, document,
        UploadFile(file=io.BytesIO("Dépôt des dossiers de licence avant le 15 juillet.".encode()),
                   filename="v2.txt"), iit)
    assert "1er juillet" not in _textes(db_session, "dépôt des dossiers de licence")   # v1 cachée
    traiter_taches(db_session)
    textes = _textes(db_session, "dépôt des dossiers de licence")
    assert "15 juillet" in textes and "1er juillet" not in textes
    anciennes = select(VersionDocument.id).where(VersionDocument.document_id == document.id,
                                                 VersionDocument.est_courante.is_(False))
    assert db_session.query(ChunkDocument).filter(ChunkDocument.version_id.in_(anciennes)).count() == 0


def test_passages_d_un_autre_modele_ignores(db_session, iit):
    _doc(db_session, iit, FRAIS)
    traiter_taches(db_session)
    db_session.query(ChunkDocument).update({ChunkDocument.modele_embedding: "ancien-modele"})
    assert rechercher_passages(db_session, "frais du cycle préparatoire") == []


# ----------------------------------------------------------------------------- filtres

def test_filtres_etablissement_type_et_formation(db_session, iit, isb):
    formation = Formation(etablissement_id=iit.etablissement_id, code="TEST_SA46", nom="Licence test",
                          cycle="licence", duree_annees=3, statut_publication="publie",)
    db_session.add(formation)
    db_session.flush()
    _doc(db_session, iit, "Frais de la licence test : 4500 TND par an.", "Licence", "tarifs", formation_id=formation.id)
    _doc(db_session, iit, "Règlement général : frais payables en trois tranches.", "Général", "reglement")
    _doc(db_session, isb, "Frais du master MPC : 7200 TND par an.", "MPC", "tarifs")
    traiter_taches(db_session)

    etab_iit = iit.etablissement_id
    assert "7200" in _textes(db_session, "frais du master MPC")
    assert "7200" not in _textes(db_session, "frais du master MPC", etablissement_id=etab_iit)
    textes = _textes(db_session, "frais", type_document="reglement")
    assert "trois tranches" in textes and "4500" not in textes and "7200" not in textes
    textes = _textes(db_session, "frais", formation_id=formation.id)
    assert "4500" in textes and "trois tranches" in textes and "7200" not in textes   # + documents généraux


def test_question_vide_et_base_vide(db_session, monkeypatch):
    appels = []
    monkeypatch.setattr(recherche_service, "generer_embeddings", lambda t, h=None: appels.append(t))
    assert rechercher_passages(db_session, "   ") == [] and appels == []
    monkeypatch.setattr(recherche_service, "generer_embeddings", faux_embeddings)
    assert rechercher_passages(db_session, "question sur un sujet absent", score_min=0.99) == []


# ----------------------------------------------------------------------------- alimentation

def test_tache_en_echec_puis_reessayee(db_session, iit, monkeypatch):
    document = _doc(db_session, iit, FRAIS)

    def panne(textes, http_client=None):
        raise EmbeddingError("Le service d'embedding est injoignable (Ollama est-il démarré ?).")
    monkeypatch.setattr(passage_service, "generer_embeddings", panne)
    bilans = traiter_taches(db_session)
    assert bilans[0].statut == "echec" and "injoignable" in bilans[0].message

    monkeypatch.setattr(passage_service, "generer_embeddings", faux_embeddings)
    bilans = traiter_taches(db_session)                   # l'échec est retenté
    assert bilans[0].statut == "termine" and bilans[0].nb_chunks >= 1
    tache = db_session.scalar(select(TacheSynchronisation).where(TacheSynchronisation.document_id == document.id))
    assert tache.nb_tentatives == 2 and tache.message_erreur is None
    assert traiter_taches(db_session) == []               # plus rien à faire


def test_abandon_apres_le_nombre_max_de_tentatives(db_session, iit, monkeypatch):
    _doc(db_session, iit, FRAIS)
    monkeypatch.setattr(passage_service, "generer_embeddings",
                        lambda t, h=None: (_ for _ in ()).throw(EmbeddingError("panne")))
    for _ in range(settings.indexation_max_tentatives):
        assert traiter_taches(db_session)[0].statut == "echec"
    assert traiter_taches(db_session) == []


# ----------------------------------------------------------------------------- API

@pytest.fixture
def entete(db_session, iit):
    return {"Authorization": f"Bearer {create_access_token(iit.id, iit.role)}"}


def test_api_recherche_et_indexation(client, db_session, iit, entete):
    _doc(db_session, iit, FRAIS, "Frais")
    _doc(db_session, iit, BROUILLON, "Projet", publier=False)

    reponse = client.post("/api/v1/documents/indexation", headers=entete)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()[0]["statut"] == "termine"

    reponse = client.get("/api/v1/recherche", headers=entete, params={"q": "frais du cycle préparatoire"})
    assert reponse.status_code == 200, reponse.text
    resultats = reponse.json()
    assert "5800 TND" in resultats[0]["texte"]
    assert resultats[0]["source"]["citation"].startswith("Frais (doc.txt, version 1)")
    assert all("9999" not in r["texte"] for r in resultats)


def test_api_reservee_aux_responsables(client, db_session):
    assert client.get("/api/v1/recherche", params={"q": "frais"}).status_code == 401
    candidat = Utilisateur(email="sa46.candidat@example.com", mot_de_passe_hash="x", role="candidat",
                           nom="Test", prenom="SA46")
    db_session.add(candidat)
    db_session.flush()
    entete = {"Authorization": f"Bearer {create_access_token(candidat.id, candidat.role)}"}
    assert client.get("/api/v1/recherche", headers=entete, params={"q": "frais"}).status_code == 403
    assert client.post("/api/v1/documents/indexation", headers=entete).status_code == 403


def test_api_modele_injoignable_503(client, entete, monkeypatch):
    def panne(textes, http_client=None):
        raise EmbeddingError("Le service d'embedding est injoignable (Ollama est-il démarré ?).")
    monkeypatch.setattr(recherche_service, "generer_embeddings", panne)
    reponse = client.get("/api/v1/recherche", headers=entete, params={"q": "frais"})
    assert reponse.status_code == 503 and "injoignable" in reponse.json()["detail"]