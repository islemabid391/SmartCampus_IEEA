"""Tests SA-74 : API de préinscription (brouillon, modification, soumission)."""
from uuid import uuid4

import pytest

from app.core.roles import Role
from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation
from app.models.journal_action import JournalAction
from app.models.utilisateur import Preinscription, Utilisateur

BASE = "/api/v1/me/preinscriptions"
COMPLET = {
    "telephone": "+216 20 123 456", "date_naissance": "2003-05-14", "nationalite": "Tunisienne",
    "ville": "Sfax", "niveau_etudes": "licence", "diplome_obtenu": "Licence en informatique de gestion",
    "etablissement_origine": "ISGI Sfax", "annee_obtention": 2025, "moyenne": "14.75",
    "motivation": "Je souhaite devenir ingénieur en informatique.",
}


def _candidat(db, role=Role.CANDIDAT, actif=True, telephone=None):
    s = uuid4().hex[:10]
    u = Utilisateur(email=f"c-{s}@test.local", mot_de_passe_hash="x", role=role, nom="Trabelsi",
                    prenom="Eya", actif=actif, telephone=telephone,
                    etablissement_id=_etab(db).id if role == Role.RESPONSABLE else None)
    db.add(u)
    db.flush()
    return u


def _etab(db):
    e = Etablissement(code=f"E{uuid4().hex[:8]}", nom="Etab test")
    db.add(e)
    db.flush()
    return e


def _formation(db, statut="publie"):
    f = Formation(etablissement_id=_etab(db).id, code=f"F{uuid4().hex[:8]}", nom="Génie Informatique",
                  cycle="ingenieur", duree_annees=3, statut_publication=statut)
    db.add(f)
    db.flush()
    return f


def _h(u):
    return {"Authorization": f"Bearer {create_access_token(u.id, u.role)}"}


@pytest.fixture
def ctx(db_session):
    return db_session, _candidat(db_session, telephone="+21620000000"), _formation(db_session)


def test_creer_un_brouillon_minimal_reprend_le_telephone_du_profil(client, ctx):
    db, u, f = ctx
    r = client.post(BASE, json={"formation_id": f.id}, headers=_h(u))
    assert r.status_code == 201
    d = r.json()
    assert d["statut"] == "brouillon" and d["formation_nom"] == "Génie Informatique"
    assert d["telephone"] == "+21620000000"
    assert "date_naissance" in d["champs_manquants"] and "telephone" not in d["champs_manquants"]


def test_creer_avec_toutes_les_informations(client, ctx):
    db, u, f = ctx
    r = client.post(BASE, json={"formation_id": f.id, **COMPLET}, headers=_h(u))
    assert r.status_code == 201 and r.json()["champs_manquants"] == []
    assert r.json()["moyenne"] == "14.75"


def test_un_seul_dossier_par_formation(client, ctx):
    db, u, f = ctx
    assert client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).status_code == 201
    r = client.post(BASE, json={"formation_id": f.id}, headers=_h(u))
    assert r.status_code == 409 and "déjà" in r.json()["detail"]


def test_formation_inconnue_ou_non_publiee(client, db_session, ctx):
    db, u, _ = ctx
    assert client.post(BASE, json={"formation_id": 999999}, headers=_h(u)).status_code == 404
    brouillon = _formation(db, statut="brouillon")
    assert client.post(BASE, json={"formation_id": brouillon.id}, headers=_h(u)).status_code == 409


def test_sauvegarde_partielle_du_brouillon(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).json()["id"]
    r = client.put(f"{BASE}/{pid}", json={"nationalite": "  Tunisienne ", "ville": "Sfax"}, headers=_h(u))
    assert r.status_code == 200 and r.json()["nationalite"] == "Tunisienne" and r.json()["ville"] == "Sfax"
    r = client.put(f"{BASE}/{pid}", json={"ville": None}, headers=_h(u))     # null efface, absent ne touche pas
    assert r.json()["ville"] is None and r.json()["nationalite"] == "Tunisienne"
    assert r.json()["date_modification"] is not None


@pytest.mark.parametrize("champ,valeur", [
    ("moyenne", "21"), ("moyenne", "-1"), ("annee_obtention", 1900), ("annee_obtention", 2999),
    ("date_naissance", "2020-01-01"), ("date_naissance", "1900-01-01"), ("telephone", "abc"),
    ("niveau_etudes", "doctorat"), ("inconnu", "x"),
])
def test_valeurs_invalides_refusees(client, ctx, champ, valeur):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).json()["id"]
    assert client.put(f"{BASE}/{pid}", json={champ: valeur}, headers=_h(u)).status_code == 422


def test_soumission_refusee_si_champs_obligatoires_manquants(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id, "nationalite": "Tunisienne"}, headers=_h(u)).json()["id"]
    r = client.post(f"{BASE}/{pid}/soumettre", json={"consentement": True}, headers=_h(u))
    assert r.status_code == 422
    manquants = r.json()["detail"]["champs_manquants"]
    assert "date_naissance" in manquants and "moyenne" in manquants and "nationalite" not in manquants
    assert db.get(Preinscription, pid).statut == "brouillon"


def test_soumission_exige_le_consentement(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id, **COMPLET}, headers=_h(u)).json()["id"]
    assert client.post(f"{BASE}/{pid}/soumettre", json={"consentement": False}, headers=_h(u)).status_code == 422
    assert client.post(f"{BASE}/{pid}/soumettre", json={}, headers=_h(u)).status_code == 422


def test_soumission_reussie_puis_dossier_verrouille(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id, **COMPLET}, headers=_h(u)).json()["id"]
    r = client.post(f"{BASE}/{pid}/soumettre", json={"consentement": True}, headers=_h(u))
    assert r.status_code == 200
    d = r.json()
    assert d["statut"] == "soumise" and d["consentement"] is True and d["date_soumission"] and d["champs_manquants"] == []
    # plus de modification, de resoumission ni de suppression
    assert client.put(f"{BASE}/{pid}", json={"ville": "Tunis"}, headers=_h(u)).status_code == 409
    assert client.post(f"{BASE}/{pid}/soumettre", json={"consentement": True}, headers=_h(u)).status_code == 409
    assert client.delete(f"{BASE}/{pid}", headers=_h(u)).status_code == 409
    evenements = {j.evenement for j in db.query(JournalAction).filter(JournalAction.utilisateur_id == u.id)}
    assert {"preinscription_brouillon_cree", "preinscription_soumise"} <= evenements


def test_soumission_refusee_si_la_formation_n_est_plus_publiee(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id, **COMPLET}, headers=_h(u)).json()["id"]
    f.statut_publication = "brouillon"
    db.flush()
    assert client.post(f"{BASE}/{pid}/soumettre", json={"consentement": True}, headers=_h(u)).status_code == 409


def test_supprimer_un_brouillon(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).json()["id"]
    assert client.delete(f"{BASE}/{pid}", headers=_h(u)).status_code == 204
    assert client.get(f"{BASE}/{pid}", headers=_h(u)).status_code == 404
    assert client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).status_code == 201   # on peut recommencer


def test_lister_ses_preinscriptions_seulement(client, ctx):
    db, u, f = ctx
    autre = _candidat(db)
    client.post(BASE, json={"formation_id": f.id}, headers=_h(u))
    client.post(BASE, json={"formation_id": f.id}, headers=_h(autre))
    liste = client.get(BASE, headers=_h(u)).json()
    assert len(liste) == 1 and liste[0]["formation_id"] == f.id


def test_un_candidat_ne_voit_pas_le_dossier_d_un_autre(client, ctx):
    db, u, f = ctx
    pid = client.post(BASE, json={"formation_id": f.id}, headers=_h(u)).json()["id"]
    intrus = _candidat(db)
    for appel in (client.get(f"{BASE}/{pid}", headers=_h(intrus)),
                  client.put(f"{BASE}/{pid}", json={"ville": "x"}, headers=_h(intrus)),
                  client.post(f"{BASE}/{pid}/soumettre", json={"consentement": True}, headers=_h(intrus)),
                  client.delete(f"{BASE}/{pid}", headers=_h(intrus))):
        assert appel.status_code == 404


def test_acces_reserve_aux_candidats_connectes(client, ctx):
    db, u, f = ctx
    assert client.get(BASE).status_code in (401, 403)
    resp = _candidat(db, role=Role.RESPONSABLE)
    assert client.get(BASE, headers=_h(resp)).status_code == 403
    inactif = _candidat(db, actif=False)
    assert client.get(BASE, headers=_h(inactif)).status_code in (401, 403)


def test_complete_un_brouillon_cree_par_le_chat(client, ctx):
    """SA-63 crée un brouillon vide ; SA-74 permet de le compléter puis de le soumettre."""
    db, u, f = ctx
    p = Preinscription(utilisateur_id=u.id, formation_id=f.id, statut="brouillon")
    db.add(p)
    db.flush()
    assert client.put(f"{BASE}/{p.id}", json=COMPLET, headers=_h(u)).status_code == 200
    assert client.post(f"{BASE}/{p.id}/soumettre", json={"consentement": True}, headers=_h(u)).json()["statut"] == "soumise"
