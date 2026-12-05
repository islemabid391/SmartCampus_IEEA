"""API de gestion des documents officiels (SA-41) et stockage des fichiers (SA-42)."""

import hashlib

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.models.catalogue import Etablissement, Formation
from app.models.document import Document, TacheSynchronisation, VersionDocument
from app.models.utilisateur import Utilisateur

URL = "/api/v1/documents"
CONTENU_PDF = b"%PDF-1.4 brochure officielle de test"


# ----------------------------------------------------------------- préparation

@pytest.fixture(autouse=True)
def stockage_temporaire(tmp_path, monkeypatch):
    """Les fichiers des tests vont dans un dossier temporaire, effacé après les tests."""
    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))
    return tmp_path / "documents"


def _etablissement(db, code):
    etab = db.scalar(select(Etablissement).where(Etablissement.code == code))
    assert etab is not None, f"Établissement {code} absent : lancez d'abord scripts.seed"
    return etab


def _utilisateur(db, email, role, etablissement=None):
    user = Utilisateur(
        email=email, mot_de_passe_hash=hash_password("MotDePasse123"), role=role,
        nom="Test", prenom="Doc", etablissement_id=etablissement.id if etablissement else None,
    )
    db.add(user)
    db.flush()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


@pytest.fixture
def iit(db_session):
    return _etablissement(db_session, "IIT")


@pytest.fixture
def entete_iit(db_session, iit):
    return _utilisateur(db_session, "resp.doc.iit@example.com", "responsable", iit)


@pytest.fixture
def entete_isb(db_session):
    return _utilisateur(db_session, "resp.doc.isb@example.com", "responsable",
                        _etablissement(db_session, "ISB"))


@pytest.fixture
def formation_iit(db_session, iit):
    formation = Formation(etablissement_id=iit.id, code="TEST_DOC_IIT", nom="Formation doc test",
                          cycle="licence", duree_annees=3)
    db_session.add(formation)
    db_session.flush()
    return formation


def _envoyer(client, entete, nom="brochure.pdf", contenu=CONTENU_PDF, **champs):
    donnees = {"titre": "Brochure licence", "type_document": "brochure", **champs}
    return client.post(URL, headers=entete, data=donnees,
                       files={"fichier": (nom, contenu, "application/pdf")})


@pytest.fixture
def document(client, entete_iit, formation_iit):
    reponse = _envoyer(client, entete_iit, formation_id=formation_iit.id, langue="fr")
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


# ----------------------------------------------------------------- accès réservé

def test_sans_connexion_refuse(client):
    assert client.get(URL).status_code == 401


def test_candidat_refuse(client, db_session):
    entete = _utilisateur(db_session, "candidat.doc@example.com", "candidat")
    assert client.get(URL, headers=entete).status_code == 403
    assert _envoyer(client, entete).status_code == 403


def test_responsable_autre_etablissement_ne_voit_pas_le_document(client, document, entete_isb):
    assert client.get(f"{URL}/{document['id']}", headers=entete_isb).status_code == 404
    assert client.post(f"{URL}/{document['id']}/publier", headers=entete_isb).status_code == 404
    ids = [d["id"] for d in client.get(URL, headers=entete_isb).json()]
    assert document["id"] not in ids


# ----------------------------------------------------------------- ajout + stockage (SA-42)

def test_ajout_enregistre_fichier_et_informations(client, db_session, document, stockage_temporaire, formation_iit):
    assert document["statut_publication"] == "brouillon"
    assert document["titre"] == "Brochure licence"
    assert document["type_document"] == "brochure"
    assert document["formation_id"] == formation_iit.id
    [version] = document["versions"]
    assert version["numero_version"] == 1 and version["est_courante"] is True
    assert version["nom_fichier"] == "brochure.pdf"
    assert version["taille_octets"] == len(CONTENU_PDF)
    assert version["empreinte"] == hashlib.sha256(CONTENU_PDF).hexdigest()

    # lien entre le fichier et ses informations
    ligne = db_session.get(VersionDocument, version["id"])
    fichier = stockage_temporaire / ligne.url_fichier
    assert fichier.read_bytes() == CONTENU_PDF
    assert ligne.url_fichier.startswith(f"{document['id']}/v1_")


def test_format_refuse(client, db_session, entete_iit):
    avant = db_session.scalar(select(Document.id).order_by(Document.id.desc()).limit(1))
    reponse = _envoyer(client, entete_iit, nom="virus.exe")
    assert reponse.status_code == 422
    assert "Format" in reponse.json()["detail"]
    apres = db_session.scalar(select(Document.id).order_by(Document.id.desc()).limit(1))
    assert avant == apres  # rien n'a été créé


def test_fichier_vide_refuse(client, entete_iit, stockage_temporaire):
    reponse = _envoyer(client, entete_iit, contenu=b"")
    assert reponse.status_code == 422
    assert not any(p.is_file() for p in stockage_temporaire.rglob("*"))


def test_fichier_trop_gros_refuse(client, entete_iit, monkeypatch, stockage_temporaire):
    monkeypatch.setattr(settings, "documents_taille_max_mo", 1)
    reponse = _envoyer(client, entete_iit, contenu=b"x" * (1024 * 1024 + 1))
    assert reponse.status_code == 422
    assert not any(p.is_file() for p in stockage_temporaire.rglob("*"))


def test_nom_de_fichier_dangereux_neutralise(client, entete_iit, stockage_temporaire):
    reponse = _envoyer(client, entete_iit, nom="../../pirate.pdf")
    assert reponse.status_code == 201
    assert reponse.json()["versions"][0]["nom_fichier"] == "pirate.pdf"
    assert not (stockage_temporaire.parent / "pirate.pdf").exists()


def test_formation_d_un_autre_etablissement_refusee(client, db_session, entete_isb, formation_iit):
    reponse = _envoyer(client, entete_isb, formation_id=formation_iit.id)
    assert reponse.status_code == 422


# ----------------------------------------------------------------- consultation et modification

def test_lister_avec_filtres(client, document, entete_iit):
    reponse = client.get(URL, headers=entete_iit, params={"statut_publication": "brouillon"})
    assert document["id"] in [d["id"] for d in reponse.json()]
    reponse = client.get(URL, headers=entete_iit, params={"statut_publication": "publie"})
    assert document["id"] not in [d["id"] for d in reponse.json()]


def test_modifier_informations(client, document, entete_iit):
    reponse = client.patch(f"{URL}/{document['id']}", headers=entete_iit,
                           json={"titre": "Brochure 2026-2027", "type_document": "reglement"})
    assert reponse.status_code == 200
    assert reponse.json()["titre"] == "Brochure 2026-2027"
    assert reponse.json()["type_document"] == "reglement"


def test_modifier_titre_vide_refuse(client, document, entete_iit):
    reponse = client.patch(f"{URL}/{document['id']}", headers=entete_iit, json={"titre": None})
    assert reponse.status_code == 422


def test_telecharger_version(client, document, entete_iit):
    reponse = client.get(f"{URL}/{document['id']}/versions/1/fichier", headers=entete_iit)
    assert reponse.status_code == 200
    assert reponse.content == CONTENU_PDF
    assert client.get(f"{URL}/{document['id']}/versions/9/fichier", headers=entete_iit).status_code == 404


# ----------------------------------------------------------------- versions, publication, retrait

def _taches(db, document_id):
    return [t.type_operation for t in db.scalars(
        select(TacheSynchronisation).where(TacheSynchronisation.document_id == document_id)
        .order_by(TacheSynchronisation.id)
    )]


def test_nouvelle_version_devient_courante(client, document, entete_iit):
    reponse = client.post(f"{URL}/{document['id']}/versions", headers=entete_iit,
                          data={"commentaire": "Tarifs mis à jour"},
                          files={"fichier": ("brochure_v2.pdf", b"%PDF version 2", "application/pdf")})
    assert reponse.status_code == 201
    assert reponse.json()["numero_version"] == 2

    versions = client.get(f"{URL}/{document['id']}", headers=entete_iit).json()["versions"]
    assert [(v["numero_version"], v["est_courante"]) for v in versions] == [(2, True), (1, False)]
    # l'ancienne version reste téléchargeable
    ancienne = client.get(f"{URL}/{document['id']}/versions/1/fichier", headers=entete_iit)
    assert ancienne.content == CONTENU_PDF


def test_publier_puis_retirer(client, db_session, document, entete_iit):
    doc_id = document["id"]
    reponse = client.post(f"{URL}/{doc_id}/publier", headers=entete_iit)
    assert reponse.status_code == 200 and reponse.json()["statut_publication"] == "publie"
    assert client.post(f"{URL}/{doc_id}/publier", headers=entete_iit).status_code == 409

    client.post(f"{URL}/{doc_id}/versions", headers=entete_iit,
                files={"fichier": ("v2.pdf", b"%PDF v2", "application/pdf")})

    reponse = client.post(f"{URL}/{doc_id}/retirer", headers=entete_iit)
    assert reponse.status_code == 200 and reponse.json()["statut_publication"] == "archive"
    assert client.post(f"{URL}/{doc_id}/retirer", headers=entete_iit).status_code == 409

    # le futur RAG saura quoi ajouter, mettre à jour puis supprimer de sa base
    assert _taches(db_session, doc_id) == ["ajout", "modification", "suppression"]
    # rien n'est effacé
    assert len(client.get(f"{URL}/{doc_id}", headers=entete_iit).json()["versions"]) == 2


def test_document_retire_refuse_une_nouvelle_version(client, document, entete_iit):
    client.post(f"{URL}/{document['id']}/retirer", headers=entete_iit)
    reponse = client.post(f"{URL}/{document['id']}/versions", headers=entete_iit,
                          files={"fichier": ("v2.pdf", b"%PDF v2", "application/pdf")})
    assert reponse.status_code == 409
    # il peut être republié
    assert client.post(f"{URL}/{document['id']}/publier", headers=entete_iit).status_code == 200