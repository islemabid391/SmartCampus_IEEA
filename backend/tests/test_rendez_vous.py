"""Tests SA-75 : créneaux, réservation (blocage d'un créneau pris), confirmation, annulation."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.roles import Role
from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation
from app.models.journal_action import JournalAction
from app.models.utilisateur import CreneauRendezVous, Preinscription, RendezVous, Utilisateur

CRENEAUX = "/api/v1/responsable/creneaux"
RESP_RDV = "/api/v1/responsable/rendez-vous"
MES_RDV = "/api/v1/me/rendez-vous"


def _h(u):
    return {"Authorization": f"Bearer {create_access_token(u.id, u.role)}"}


def _user(db, role, etab=None, actif=True):
    s = uuid4().hex[:10]
    u = Utilisateur(email=f"u-{s}@test.local", mot_de_passe_hash="x", role=role, nom="Nom", prenom="Prenom",
                    actif=actif, etablissement_id=etab.id if role == Role.RESPONSABLE else None)
    db.add(u)
    db.flush()
    return u


def _etab(db):
    e = Etablissement(code=f"E{uuid4().hex[:8]}", nom="Etab")
    db.add(e)
    db.flush()
    return e


def _formation(db, etab):
    f = Formation(etablissement_id=etab.id, code=f"F{uuid4().hex[:8]}", nom="Génie Informatique",
                  cycle="ingenieur", duree_annees=3, statut_publication="publie")
    db.add(f)
    db.flush()
    return f


def _preinscription(db, candidat, formation, statut="soumise"):
    p = Preinscription(utilisateur_id=candidat.id, formation_id=formation.id, statut=statut)
    db.add(p)
    db.flush()
    return p


def _creneau(db, resp, heures=48, duree=30):
    debut = datetime.now(timezone.utc) + timedelta(hours=heures)
    c = CreneauRendezVous(responsable_id=resp.id, debut=debut, fin=debut + timedelta(minutes=duree),
                          lieu_ou_lien="Salle 3")
    db.add(c)
    db.flush()
    return c


@pytest.fixture
def ctx(db_session):
    db = db_session
    etab = _etab(db)
    resp = _user(db, Role.RESPONSABLE, etab)
    cand = _user(db, Role.CANDIDAT)
    formation = _formation(db, etab)
    pre = _preinscription(db, cand, formation)
    return db, etab, resp, cand, formation, pre


def _iso(dt):
    return dt.isoformat()


# ------------------------------------------------------------------------------------ créneaux
def test_responsable_cree_et_liste_un_creneau(client, ctx):
    db, _, resp, *_ = ctx
    debut = datetime.now(timezone.utc) + timedelta(days=2)
    r = client.post(CRENEAUX, headers=_h(resp), json={
        "debut": _iso(debut), "fin": _iso(debut + timedelta(minutes=30)), "lieu_ou_lien": "  Bureau 12 "})
    assert r.status_code == 201, r.text
    assert r.json()["reserve"] is False and r.json()["lieu_ou_lien"] == "Bureau 12"
    liste = client.get(CRENEAUX, headers=_h(resp)).json()
    assert [c["id"] for c in liste] == [r.json()["id"]]


@pytest.mark.parametrize("debut_h,duree_min,attendu", [
    (-2, 30, 422),      # dans le passé
    (24, 0, 422),       # fin = début
    (24, -10, 422),     # fin avant début
    (24, 5, 422),       # trop court
    (24, 300, 422),     # trop long
])
def test_creneau_invalide(client, ctx, debut_h, duree_min, attendu):
    _, _, resp, *_ = ctx
    debut = datetime.now(timezone.utc) + timedelta(hours=debut_h)
    r = client.post(CRENEAUX, headers=_h(resp), json={
        "debut": _iso(debut), "fin": _iso(debut + timedelta(minutes=duree_min))})
    assert r.status_code == attendu


def test_creneau_sans_fuseau_refuse(client, ctx):
    _, _, resp, *_ = ctx
    r = client.post(CRENEAUX, headers=_h(resp), json={"debut": "2030-01-01T10:00:00", "fin": "2030-01-01T10:30:00"})
    assert r.status_code == 422


def test_creneau_chevauchant_refuse(client, ctx):
    db, _, resp, *_ = ctx
    c = _creneau(db, resp, heures=48, duree=60)
    r = client.post(CRENEAUX, headers=_h(resp), json={
        "debut": _iso(c.debut + timedelta(minutes=30)), "fin": _iso(c.fin + timedelta(minutes=30))})
    assert r.status_code == 409
    # un créneau collé juste après est accepté
    r = client.post(CRENEAUX, headers=_h(resp), json={"debut": _iso(c.fin), "fin": _iso(c.fin + timedelta(minutes=30))})
    assert r.status_code == 201


def test_supprimer_creneau_libre_puis_refus_si_reserve(client, ctx):
    db, _, resp, cand, _, pre = ctx
    libre, pris = _creneau(db, resp, 48), _creneau(db, resp, 72)
    assert client.delete(f"{CRENEAUX}/{libre.id}", headers=_h(resp)).status_code == 204
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": pris.id}).status_code == 201
    assert client.delete(f"{CRENEAUX}/{pris.id}", headers=_h(resp)).status_code == 409
    assert client.delete(f"{CRENEAUX}/{libre.id}", headers=_h(resp)).status_code == 404


def test_un_responsable_ne_gere_pas_les_creneaux_d_un_autre(client, ctx):
    db, etab, resp, *_ = ctx
    autre = _user(db, Role.RESPONSABLE, etab)
    c = _creneau(db, resp)
    assert client.delete(f"{CRENEAUX}/{c.id}", headers=_h(autre)).status_code == 404
    assert client.get(CRENEAUX, headers=_h(autre)).json() == []


# ------------------------------------------------------------------------------------ consultation
def test_creneaux_disponibles_filtres(client, ctx):
    db, etab, resp, cand, formation, pre = ctx
    libre = _creneau(db, resp, 48)
    _creneau(db, resp, -5)                                         # passé : absent
    reserve = _creneau(db, resp, 72)
    db.add(RendezVous(preinscription_id=pre.id, responsable_id=resp.id, creneau_id=reserve.id,
                      date_heure=reserve.debut, statut="confirme"))
    autre_etab_resp = _user(db, Role.RESPONSABLE, _etab(db))
    _creneau(db, autre_etab_resp, 50)                              # autre établissement : absent
    db.flush()
    r = client.get(f"{MES_RDV}/creneaux", params={"preinscription_id": pre.id}, headers=_h(cand))
    assert r.status_code == 200, r.text
    assert [c["id"] for c in r.json()] == [libre.id]


def test_creneaux_disponibles_preinscription_d_un_autre_candidat(client, ctx):
    db, _, _, _, _, pre = ctx
    intrus = _user(db, Role.CANDIDAT)
    r = client.get(f"{MES_RDV}/creneaux", params={"preinscription_id": pre.id}, headers=_h(intrus))
    assert r.status_code == 404


# ------------------------------------------------------------------------------------ réservation
def test_reserver_puis_creneau_bloque(client, ctx):
    db, etab, resp, cand, formation, pre = ctx
    c = _creneau(db, resp)
    r = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["statut"] == "propose" and d["creneau_id"] == c.id and d["lieu_ou_lien"] == "Salle 3"
    assert d["formation_nom"] == "Génie Informatique" and d["fin"] is not None

    # le créneau n'est plus proposé et un autre candidat ne peut pas le prendre
    assert client.get(f"{MES_RDV}/creneaux", params={"preinscription_id": pre.id}, headers=_h(cand)).json() == []
    autre = _user(db, Role.CANDIDAT)
    pre2 = _preinscription(db, autre, formation)
    r = client.post(MES_RDV, headers=_h(autre), json={"preinscription_id": pre2.id, "creneau_id": c.id})
    assert r.status_code == 409 and "réservé" in r.json()["detail"]
    assert db.scalar(select(RendezVous).where(RendezVous.preinscription_id == pre2.id)) is None
    # côté responsable, le créneau apparaît réservé
    assert client.get(CRENEAUX, headers=_h(resp)).json()[0]["reserve"] is True


def test_index_unique_bloque_meme_sans_le_service(ctx):
    db, _, resp, cand, formation, pre = ctx
    c = _creneau(db, resp)
    db.add(RendezVous(preinscription_id=pre.id, responsable_id=resp.id, creneau_id=c.id,
                      date_heure=c.debut, statut="propose"))
    db.flush()
    autre = _user(db, Role.CANDIDAT)
    pre2 = _preinscription(db, autre, formation)
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(RendezVous(preinscription_id=pre2.id, responsable_id=resp.id, creneau_id=c.id,
                              date_heure=c.debut, statut="confirme"))
            db.flush()


def test_reserver_exige_une_preinscription_soumise(client, ctx):
    db, _, resp, cand, formation, _ = ctx
    brouillon = _preinscription(db, _user(db, Role.CANDIDAT), formation, statut="brouillon")
    proprietaire = db.get(Utilisateur, brouillon.utilisateur_id)
    c = _creneau(db, resp)
    r = client.post(MES_RDV, headers=_h(proprietaire), json={"preinscription_id": brouillon.id, "creneau_id": c.id})
    assert r.status_code == 409 and "Soumettez" in r.json()["detail"]


def test_un_seul_rendez_vous_en_cours_par_preinscription(client, ctx):
    db, _, resp, cand, _, pre = ctx
    c1, c2 = _creneau(db, resp, 48), _creneau(db, resp, 72)
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c1.id}).status_code == 201
    r = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c2.id})
    assert r.status_code == 409


def test_reserver_creneau_passe_inconnu_ou_autre_etablissement(client, ctx):
    db, _, resp, cand, _, pre = ctx
    passe = _creneau(db, resp, -3)
    ailleurs = _creneau(db, _user(db, Role.RESPONSABLE, _etab(db)), 48)
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": passe.id}).status_code == 409
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": ailleurs.id}).status_code == 404
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": 999999}).status_code == 404


def test_reserver_avec_la_preinscription_d_un_autre_candidat(client, ctx):
    db, _, resp, _, _, pre = ctx
    intrus = _user(db, Role.CANDIDAT)
    c = _creneau(db, resp)
    r = client.post(MES_RDV, headers=_h(intrus), json={"preinscription_id": pre.id, "creneau_id": c.id})
    assert r.status_code == 404


def test_corps_invalide(client, ctx):
    _, _, _, cand, *_ = ctx
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": 0, "creneau_id": 1}).status_code == 422
    assert client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": 1}).status_code == 422


# ------------------------------------------------------------------------------------ confirmation
def test_confirmer_un_rendez_vous(client, ctx):
    db, _, resp, cand, _, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    vus = client.get(RESP_RDV, headers=_h(resp)).json()
    assert [v["id"] for v in vus] == [rid] and vus[0]["candidat_nom"] == "Prenom Nom"
    r = client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(resp))
    assert r.status_code == 200 and r.json()["statut"] == "confirme"
    assert client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(resp)).status_code == 409
    assert client.get(RESP_RDV, params={"statut": "confirme"}, headers=_h(resp)).json()[0]["id"] == rid
    assert client.get(RESP_RDV, params={"statut": "bidon"}, headers=_h(resp)).status_code == 422
    assert client.get(MES_RDV, headers=_h(cand)).json()[0]["statut"] == "confirme"


def test_un_autre_responsable_ne_peut_pas_confirmer(client, ctx):
    db, etab, resp, cand, _, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    autre = _user(db, Role.RESPONSABLE, etab)
    assert client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(autre)).status_code == 404


def test_le_candidat_ne_peut_pas_confirmer(client, ctx):
    _, _, _, cand, *_ = ctx
    assert client.post(f"{RESP_RDV}/1/confirmer", headers=_h(cand)).status_code == 403


# ------------------------------------------------------------------------------------ annulation
def test_annulation_par_le_candidat_libere_le_creneau(client, ctx):
    db, _, resp, cand, formation, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    r = client.post(f"{MES_RDV}/{rid}/annuler", headers=_h(cand))
    assert r.status_code == 200 and r.json()["statut"] == "annule"
    assert client.post(f"{MES_RDV}/{rid}/annuler", headers=_h(cand)).status_code == 409
    # le créneau est de nouveau réservable, y compris par un autre candidat
    autre = _user(db, Role.CANDIDAT)
    pre2 = _preinscription(db, autre, formation)
    assert client.post(MES_RDV, headers=_h(autre), json={"preinscription_id": pre2.id, "creneau_id": c.id}).status_code == 201


def test_annulation_par_le_responsable_apres_confirmation(client, ctx):
    db, _, resp, cand, _, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(resp))
    r = client.post(f"{RESP_RDV}/{rid}/annuler", headers=_h(resp))
    assert r.status_code == 200 and r.json()["statut"] == "annule"
    assert client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(resp)).status_code == 409


def test_un_candidat_ne_peut_pas_annuler_le_rdv_d_un_autre(client, ctx):
    db, _, resp, cand, _, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    intrus = _user(db, Role.CANDIDAT)
    assert client.post(f"{MES_RDV}/{rid}/annuler", headers=_h(intrus)).status_code == 404


# ------------------------------------------------------------------------------------ accès & audit
@pytest.mark.parametrize("methode,url", [
    ("get", f"{CRENEAUX}"), ("post", f"{CRENEAUX}"), ("get", RESP_RDV),
    ("get", MES_RDV), ("post", MES_RDV), ("get", f"{MES_RDV}/creneaux?preinscription_id=1"),
])
def test_authentification_requise(client, methode, url):
    assert getattr(client, methode)(url).status_code in (401, 403)


def test_roles_croises_refuses(client, ctx):
    _, _, resp, cand, *_ = ctx
    assert client.get(CRENEAUX, headers=_h(cand)).status_code == 403
    assert client.get(MES_RDV, headers=_h(resp)).status_code == 403


def test_evenements_journalises(client, ctx):
    db, _, resp, cand, _, pre = ctx
    c = _creneau(db, resp)
    rid = client.post(MES_RDV, headers=_h(cand), json={"preinscription_id": pre.id, "creneau_id": c.id}).json()["id"]
    client.post(f"{RESP_RDV}/{rid}/confirmer", headers=_h(resp))
    evenements = set(db.scalars(select(JournalAction.evenement)).all())
    assert {"rendez_vous_reserve", "rendez_vous_confirme"} <= evenements
