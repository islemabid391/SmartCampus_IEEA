from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models.catalogue import (
    ConditionAdmission, Etablissement, Formation, Passerelle, Specialite, Tarif,
)


@pytest.fixture
def jeu(db_session):
    etab = db_session.query(Etablissement).first()
    assert etab is not None
    f = Formation(etablissement_id=etab.id, code="SA86_PUB", nom="Licence Zorglub SA86",
                  cycle="licence", duree_annees=3, statut_publication="publie",
                  debouches="Analyste")
    brouillon = Formation(etablissement_id=etab.id, code="SA86_BRO", nom="Licence Brouillon SA86",
                          cycle="licence", duree_annees=3, statut_publication="brouillon")
    db_session.add_all([f, brouillon])
    db_session.flush()
    db_session.add_all([
        Specialite(formation_id=f.id, nom="Data"),
        Tarif(formation_id=f.id, frais_scolarite=Decimal("3500"), devise="TND",
              modalites_paiement="3 tranches", statut_publication="publie"),
        Tarif(formation_id=f.id, frais_scolarite=Decimal("1"), devise="TND",
              statut_publication="brouillon"),
        Tarif(formation_id=f.id, frais_scolarite=Decimal("2"), devise="TND",
              statut_publication="publie", valide_au=date.today() - timedelta(days=5)),
        ConditionAdmission(formation_id=f.id, type="diplome", description="Baccalauréat",
                           statut_publication="publie"),
        ConditionAdmission(formation_id=f.id, type="moyenne", description="secret",
                           statut_publication="brouillon"),
        Passerelle(formation_id=f.id, formation_cible="Master X", statut_publication="publie"),
    ])
    db_session.flush()
    return f, brouillon


def test_liste_publique_sans_authentification(client, jeu):
    r = client.get("/api/v1/formations?q=zorglub")
    assert r.status_code == 200
    noms = [x["nom"] for x in r.json()]
    assert "Licence Brouillon SA86" not in noms


def test_liste_filtre_cycle_et_exclut_brouillons(client, jeu):
    r = client.get("/api/v1/formations?cycle=licence")
    assert r.status_code == 200
    codes = [x["code"] for x in r.json()]
    assert "SA86_PUB" in codes and "SA86_BRO" not in codes
    ligne = next(x for x in r.json() if x["code"] == "SA86_PUB")
    assert ligne["specialites"] == ["Data"]
    assert ligne["tarif"]["frais_scolarite"] in ("3500", "3500.00")
    assert ligne["etablissement"]["code"]


def test_cycle_invalide_refuse(client):
    assert client.get("/api/v1/formations?cycle=nimporte").status_code == 422


def test_fiche_complete(client, jeu):
    f, _ = jeu
    r = client.get(f"/api/v1/formations/{f.id}")
    assert r.status_code == 200
    d = r.json()
    assert d["debouches"] == "Analyste"
    assert [p["nom"] for p in d["programme"]] == ["Data"]
    assert [c["description"] for c in d["prerequis"]] == ["Baccalauréat"]
    assert len(d["tarifs"]) == 1
    assert d["tarifs"][0]["modalites_paiement"] == "3 tranches"
    assert d["passerelles"][0]["formation_cible"] == "Master X"


def test_fiche_brouillon_ou_inconnue_404(client, jeu):
    _, brouillon = jeu
    assert client.get(f"/api/v1/formations/{brouillon.id}").status_code == 404
    assert client.get("/api/v1/formations/99999999").status_code == 404
