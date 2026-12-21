"""Tests SA-87 : API d'orientation personnalisée depuis l'interface."""
from decimal import Decimal

import pytest

from app.models.catalogue import ConditionAdmission, Etablissement, Formation

URL = "/api/v1/orientation"
PROFIL = {
    "niveau_scolaire": "Terminale",
    "section_bac": "Mathématiques",
    "centres_interet": ["Astronomie"],
    "objectif_professionnel": "Licence",
    "moyenne": 14,
}


@pytest.fixture
def catalogue(db_session):
    etab = Etablissement(code="TST", nom="Institut de test")
    db_session.add(etab)
    db_session.flush()

    def formation(code, nom, cycle, statut="publie", description=None):
        f = Formation(etablissement_id=etab.id, code=code, nom=nom, cycle=cycle, duree_annees=3,
                      statut_publication=statut, description=description)
        db_session.add(f)
        db_session.flush()
        return f

    licence = formation("TST-LIC-ASTRO", "Licence en Astronomie", "licence")
    ingenieur = formation("TST-ING-ASTRO", "Cycle ingénieur en Astronomie", "ingenieur")
    prepa = formation("TST-PREPA", "Cycle préparatoire", "prepa", description="Mathématiques et astronomie.")
    formation("TST-CACHEE", "Licence Astronomie avancée", "licence", statut="brouillon")
    db_session.add_all([
        ConditionAdmission(formation_id=licence.id, type="moyenne", valeur_min=Decimal("12"),
                           niveau_requis="Baccalauréat", statut_publication="publie"),
        ConditionAdmission(formation_id=licence.id, type="diplome", statut_publication="publie",
                           description="Baccalauréat (sections Mathématiques ou Sciences techniques)"),
        ConditionAdmission(formation_id=licence.id, type="dossier", description="Étude du dossier",
                           statut_publication="publie"),
        ConditionAdmission(formation_id=ingenieur.id, type="concours", description="Concours d'accès",
                           statut_publication="publie"),
    ])
    db_session.flush()
    return {"licence": licence, "ingenieur": ingenieur, "prepa": prepa}




def test_profil_incomplet_renvoie_les_informations_a_demander(client, catalogue):
    r = client.post(URL, json={"niveau_scolaire": "Terminale"})
    assert r.status_code == 200
    d = r.json()
    assert d["complet"] is False and d["recommandations"] == []
    assert [i["champ"] for i in d["informations_manquantes"]] == [
        "section_bac", "centres_interet", "objectif_professionnel"]
    assert d["question"] == d["informations_manquantes"][0]["question"]


def test_corps_vide_accepte(client):
    r = client.post(URL, json={})
    assert r.status_code == 200 and r.json()["complet"] is False
    assert len(r.json()["informations_manquantes"]) == 4


def test_recommandations_avec_raisons_et_prerequis(client, catalogue):
    r = client.post(URL, json=PROFIL)
    assert r.status_code == 200
    d = r.json()
    assert d["complet"] is True and d["avertissement"]
    assert [x["code"] for x in d["recommandations"]] == ["TST-LIC-ASTRO", "TST-PREPA"]
    licence = d["recommandations"][0]
    assert licence["compatibilite"] == "forte" and licence["score"] == 100
    assert licence["etablissement"]["code"] == "TST"
    assert any("au cœur" in x for x in licence["raisons"])
    assert "Étude du dossier" in licence["prerequis"]
    assert [e["nom"] for e in d["ecartees"]] == ["Cycle ingénieur en Astronomie"]
    assert "bac+2" in d["ecartees"][0]["raison"]


def test_formation_en_brouillon_jamais_proposee(client, catalogue):
    d = client.post(URL, json=PROFIL).json()
    tout = [x["code"] for x in d["recommandations"]] + [e["nom"] for e in d["ecartees"]]
    assert "TST-CACHEE" not in tout and "Licence Astronomie avancée" not in tout


def test_moyenne_inconnue_signalee_a_verifier(client, catalogue):
    sans = {k: v for k, v in PROFIL.items() if k != "moyenne"}
    licence = client.post(URL, json=sans).json()["recommandations"][0]
    assert any("moyenne minimale de 12" in x for x in licence["a_verifier"])
    assert licence["score"] < 100


def test_interet_en_texte_simple_et_espaces_nettoyes(client, catalogue):
    d = client.post(URL, json={**PROFIL, "centres_interet": "  Astronomie  ", "section_bac": "  Mathématiques "}).json()
    assert d["complet"] is True and d["recommandations"]


@pytest.mark.parametrize("corps", [
    {"moyenne": 25}, {"moyenne": -1}, {"niveau_scolaire": "x" * 101},
    {"centres_interet": ["a"] * 6}, {"centres_interet": ["x" * 61]},
])
def test_donnees_invalides_refusees(client, corps):
    assert client.post(URL, json=corps).status_code == 422


def test_aucun_compte_requis_et_rien_n_est_enregistre(client, catalogue, db_session):
    from app.models.utilisateur import ProfilAcademique
    avant = db_session.query(ProfilAcademique).count()
    assert client.post(URL, json=PROFIL).status_code == 200
    assert db_session.query(ProfilAcademique).count() == avant
