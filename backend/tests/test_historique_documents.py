"""Tests SA-48 : historique des changements des documents et tâches de synchronisation automatiques.

Le journal (`historique_document`) et les tâches (`tache_synchronisation`) sont alimentés par
des triggers PostgreSQL : on vérifie donc aussi un changement fait directement en SQL,
sans passer par le code Python de l'application.
"""
import io

import pytest
from fastapi import UploadFile
from sqlalchemy import select, text

from app.core.config import settings
from app.core.security import create_access_token
from app.models.catalogue import Etablissement
from app.models.document import HistoriqueDocument, TacheSynchronisation, VersionDocument
from app.models.utilisateur import Utilisateur
from app.schemas.document import DocumentUpdate
from app.services import document_service


@pytest.fixture(autouse=True)
def dossier_temporaire(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))


def _responsable(db, code, suffixe="a"):
    etab = db.scalar(select(Etablissement).where(Etablissement.code == code))
    user = Utilisateur(email=f"sa48.{code.lower()}.{suffixe}@example.com", mot_de_passe_hash="x",
                       role="responsable", nom="Test", prenom="SA48", etablissement_id=etab.id)
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def iit(db_session):
    return _responsable(db_session, "IIT")


@pytest.fixture
def isb(db_session):
    return _responsable(db_session, "ISB")


def _fichier(texte="contenu", nom="doc.txt"):
    return UploadFile(file=io.BytesIO(texte.encode()), filename=nom)


def _creer(db, responsable, titre="Doc SA-48", texte="contenu v1"):
    return document_service.creer_document(db, responsable, _fichier(texte), titre, "brochure")


def _journal(db, document_id):
    """Journal du document, du plus ancien au plus récent."""
    return list(db.scalars(
        select(HistoriqueDocument).where(HistoriqueDocument.document_id == document_id)
        .order_by(HistoriqueDocument.id)
    ))


def _taches(db, document_id):
    return list(db.scalars(
        select(TacheSynchronisation).where(TacheSynchronisation.document_id == document_id)
        .order_by(TacheSynchronisation.id)
    ))


def test_creation_d_un_brouillon_est_journalisee_sans_tache(db_session, iit):
    document = _creer(db_session, iit)
    journal = _journal(db_session, document.id)
    assert [(h.objet, h.type_operation) for h in journal] == [("document", "ajout"), ("version", "ajout")]
    assert all(h.tache_id is None for h in journal)         # un brouillon n'alimente pas le RAG
    assert _taches(db_session, document.id) == []
    assert journal[1].details["numero_version"] == 1
    assert len(journal[1].details["empreinte"]) == 64


def test_publication_cree_la_tache_et_la_relie_au_journal(db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)

    taches = _taches(db_session, document.id)
    assert [t.type_operation for t in taches] == ["ajout"]
    version = db_session.scalar(select(VersionDocument).where(
        VersionDocument.document_id == document.id, VersionDocument.est_courante.is_(True)))
    assert taches[0].version_id == version.id

    derniere = _journal(db_session, document.id)[-1]
    assert (derniere.type_operation, derniere.tache_id) == ("ajout", taches[0].id)
    assert derniere.details["champs"]["statut_publication"] == {"avant": "brouillon", "apres": "publie"}


def test_modification_enregistre_les_valeurs_avant_apres(db_session, iit):
    document = _creer(db_session, iit, titre="Ancien titre")
    document_service.publier_document(db_session, document, iit)
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="Nouveau titre"), iit)

    derniere = _journal(db_session, document.id)[-1]
    assert derniere.type_operation == "modification"
    assert derniere.details["champs"] == {"titre": {"avant": "Ancien titre", "apres": "Nouveau titre"}}
    assert [t.type_operation for t in _taches(db_session, document.id)] == ["ajout", "modification"]


def test_modification_d_un_brouillon_est_journalisee_sans_tache(db_session, iit):
    document = _creer(db_session, iit)
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="Autre"), iit)
    assert _journal(db_session, document.id)[-1].type_operation == "modification"
    assert _taches(db_session, document.id) == []


def test_pas_de_doublon_de_tache_tant_que_la_precedente_n_est_pas_traitee(db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="T2"), iit)
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="T3"), iit)

    modifications = [t for t in _taches(db_session, document.id) if t.type_operation == "modification"]
    assert len(modifications) == 1                          # une seule tâche en attente
    lignes = [h for h in _journal(db_session, document.id)
              if h.objet == "document" and h.type_operation == "modification"]
    assert len(lignes) == 2                                 # mais chaque changement est dans l'historique
    assert {h.tache_id for h in lignes} == {modifications[0].id}

    modifications[0].statut = "termine"                     # une fois traitée, un nouveau changement recrée une tâche
    db_session.flush()
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="T4"), iit)
    assert len([t for t in _taches(db_session, document.id) if t.type_operation == "modification"]) == 2


def test_nouvelle_version_d_un_document_publie(db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)
    version = document_service.ajouter_version(db_session, document, _fichier("contenu v2"), iit, "maj")

    derniere = _journal(db_session, document.id)[-1]
    assert (derniere.objet, derniere.type_operation, derniere.version_id) == ("version", "ajout", version.id)
    assert derniere.details["numero_version"] == 2 and derniere.details["commentaire"] == "maj"
    tache = _taches(db_session, document.id)[-1]
    assert (tache.type_operation, tache.version_id) == ("modification", version.id)
    assert derniere.tache_id == tache.id


def test_retrait_cree_une_tache_de_suppression_et_garde_l_historique(db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)
    document_service.retirer_document(db_session, document, iit)

    assert [t.type_operation for t in _taches(db_session, document.id)] == ["ajout", "suppression"]
    derniere = _journal(db_session, document.id)[-1]
    assert derniere.type_operation == "suppression"
    assert derniere.details["champs"]["statut_publication"] == {"avant": "publie", "apres": "archive"}


def test_retrait_d_un_brouillon_ne_cree_pas_de_tache(db_session, iit):
    document = _creer(db_session, iit)
    document_service.retirer_document(db_session, document, iit)
    assert _taches(db_session, document.id) == []


def test_l_auteur_du_changement_est_enregistre(db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)
    assert {h.utilisateur_id for h in _journal(db_session, document.id)} == {iit.id}


def test_changement_fait_directement_en_sql_est_pris_en_compte(db_session, iit):
    """Le journal et la tâche ne dépendent pas du code Python : un UPDATE SQL suffit."""
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)
    db_session.execute(text("SELECT set_config('app.utilisateur_id', '', true)"))
    db_session.execute(text("UPDATE document SET titre = 'Changé en SQL' WHERE id = :i"), {"i": document.id})

    derniere = _journal(db_session, document.id)[-1]
    assert derniere.type_operation == "modification" and derniere.utilisateur_id is None
    assert derniere.details["champs"]["titre"]["apres"] == "Changé en SQL"
    assert _taches(db_session, document.id)[-1].type_operation == "modification"


def test_suppression_definitive_garde_la_trace_dans_l_historique(db_session, iit):
    document = _creer(db_session, iit, titre="À effacer")
    document_id = document.id
    db_session.execute(text("DELETE FROM document WHERE id = :i"), {"i": document_id})

    derniere = _journal(db_session, document_id)[-1]
    assert (derniere.objet, derniere.type_operation) == ("document", "suppression")
    assert derniere.details["titre"] == "À effacer"
    assert len(_journal(db_session, document_id)) == 3     # ajout document, ajout version, suppression


def test_modification_sans_changement_reel_n_est_pas_journalisee(db_session, iit):
    document = _creer(db_session, iit, titre="Stable")
    avant = len(_journal(db_session, document.id))
    document_service.modifier_document(db_session, document, DocumentUpdate(titre="Stable"), iit)
    assert len(_journal(db_session, document.id)) == avant


# ----------------------------------------------------------------------------- API

def _entete(utilisateur):
    return {"Authorization": f"Bearer {create_access_token(utilisateur.id, utilisateur.role)}"}


def test_api_historique_du_document(client, db_session, iit):
    document = _creer(db_session, iit)
    document_service.publier_document(db_session, document, iit)

    reponse = client.get(f"/api/v1/documents/{document.id}/historique", headers=_entete(iit))
    assert reponse.status_code == 200
    lignes = reponse.json()
    assert [(l["objet"], l["type_operation"]) for l in lignes] == [
        ("document", "ajout"), ("version", "ajout"), ("document", "ajout")][::-1]
    assert lignes[0]["tache_id"] is not None and lignes[0]["utilisateur_id"] == iit.id


def test_api_historique_publier_via_api_enregistre_l_auteur(client, db_session, iit):
    document = _creer(db_session, iit)
    assert client.post(f"/api/v1/documents/{document.id}/publier", headers=_entete(iit)).status_code == 200
    lignes = client.get(f"/api/v1/documents/{document.id}/historique", headers=_entete(iit)).json()
    assert lignes[0]["type_operation"] == "ajout" and lignes[0]["utilisateur_id"] == iit.id


def test_api_historique_d_un_autre_etablissement_est_introuvable(client, db_session, iit, isb):
    document = _creer(db_session, iit)
    reponse = client.get(f"/api/v1/documents/{document.id}/historique", headers=_entete(isb))
    assert reponse.status_code == 404


def test_api_historique_reserve_aux_responsables(client, db_session, iit):
    document = _creer(db_session, iit)
    etab = db_session.scalar(select(Etablissement).where(Etablissement.code == "IIT"))
    candidat = Utilisateur(email="sa48.candidat@example.com", mot_de_passe_hash="x", role="candidat",
                           nom="Cand", prenom="SA48", etablissement_id=None)
    db_session.add(candidat)
    db_session.flush()
    assert client.get(f"/api/v1/documents/{document.id}/historique", headers=_entete(candidat)).status_code == 403
    assert client.get(f"/api/v1/documents/{document.id}/historique").status_code in (401, 403)
