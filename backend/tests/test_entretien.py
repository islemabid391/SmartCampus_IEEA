"""Tests de l'entretien interactif (SA-79) : sélection, génération, réponses, progression."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation
from app.models.entretien import QuestionEntretien
from app.models.journal_action import JournalAction
from app.models.session_entretien import ReponseEntretien
from app.models.utilisateur import Preinscription, Utilisateur
from app.services import entretien_service as es
from app.services.llm_service import LLMIndisponible

URL = "/api/v1/me/entretiens"
URL_RESP = "/api/v1/responsable/entretiens"
CHAMPS_SECRETS = {"reponse_reference", "elements_attendus", "bonne_option"}


# ----------------------------------------------------------------------------- données de test

def _utilisateur(db, email, role, etablissement=None):
    user = Utilisateur(email=email, mot_de_passe_hash="x", role=role, nom="Test", prenom="SA79",
                       etablissement_id=etablissement.id if etablissement else None)
    db.add(user)
    db.flush()
    return user


def _entete(user):
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _question(db, formation, difficulte, competence, qcm=False, enonce=None):
    q = QuestionEntretien(
        formation_id=formation.id, enonce=enonce or f"Question {difficulte} sur {competence} ?",
        type_question="choix_multiple" if qcm else "ouverte",
        options=["Réponse A", "Réponse B", "Réponse C"] if qcm else None, bonne_option=1 if qcm else None,
        reponse_reference=f"Référence {difficulte} {competence}", elements_attendus=["idée clé"],
        competence=competence, difficulte=difficulte, points=1)
    db.add(q)
    db.flush()
    return q


@pytest.fixture(autouse=True)
def reglages(monkeypatch):
    monkeypatch.setattr(es.settings, "entretien_nb_questions", 6)
    monkeypatch.setattr(es.settings, "entretien_generation_active", False)


@pytest.fixture
def etab(db_session):
    e = Etablissement(code="TSA79", nom="Établissement test SA-79")
    db_session.add(e)
    db_session.flush()
    return e


@pytest.fixture
def formation(db_session, etab):
    f = Formation(etablissement_id=etab.id, code="TSA79-LIC", nom="Licence test SA-79",
                  cycle="licence", duree_annees=3, statut_publication="publie")
    db_session.add(f)
    db_session.flush()
    return f


@pytest.fixture
def banque(db_session, formation):
    return [
        _question(db_session, formation, "facile", "algorithmique", qcm=True),
        _question(db_session, formation, "facile", "motivation"),
        _question(db_session, formation, "moyen", "programmation"),
        _question(db_session, formation, "moyen", "motivation"),
        _question(db_session, formation, "difficile", "algorithmique"),
        _question(db_session, formation, "difficile", "analyse"),
    ]


@pytest.fixture
def candidat(db_session, formation):
    user = _utilisateur(db_session, "sa79.candidat@example.com", "candidat")
    db_session.add(Preinscription(utilisateur_id=user.id, formation_id=formation.id, statut="soumise"))
    db_session.flush()
    return user


@pytest.fixture
def entete(candidat):
    return _entete(candidat)


def _repondre(client, entete, entretien, bonne=True):
    q = entretien["question_courante"]
    if q["type_question"] == "choix_multiple":
        corps = {"reponse_option": 1 if bonne else 0}
    else:
        corps = {"reponse_texte": f"Ma réponse à la question {q['ordre']}."}
    return client.post(f"{URL}/{entretien['id']}/reponses", headers=entete, json=corps)


# ----------------------------------------------------------------------------- l'agent : règles pures

def test_plan_progressif():
    assert es.plan_difficultes(6) == ["facile", "facile", "moyen", "moyen", "difficile", "difficile"]
    assert es.plan_difficultes(3) == ["facile", "moyen", "difficile"]


def _posee(type_question="ouverte", reponse_option=None, bonne_option=None, competence="x", question_id=None):
    return SimpleNamespace(type_question=type_question, reponse_option=reponse_option,
                           bonne_option=bonne_option, competence=competence, question_id=question_id)


def test_adaptation_apres_une_mauvaise_reponse():
    plan = es.plan_difficultes(3)                                   # facile, moyen, difficile
    assert es.difficulte_cible(plan, [_posee()]) == "moyen"
    juste = _posee("choix_multiple", reponse_option=1, bonne_option=1)
    faux = _posee("choix_multiple", reponse_option=0, bonne_option=1)
    assert es.difficulte_cible(plan, [juste]) == "moyen"
    assert es.difficulte_cible(plan, [faux]) == "facile"            # on redescend d'un niveau
    assert es.difficulte_cible(plan, [juste, faux]) == "moyen"


def test_choix_prefere_une_competence_nouvelle_sans_repetition(db_session, formation):
    a = _question(db_session, formation, "moyen", "algorithmique")
    b = _question(db_session, formation, "moyen", "motivation")
    posees = [_posee(competence="algorithmique", question_id=999)]
    assert es.choisir_dans_la_banque([a, b], posees, "moyen", graine=1) is b
    assert es.choisir_dans_la_banque([a, b], [_posee(question_id=a.id), _posee(question_id=b.id)],
                                     "moyen", graine=1) is None


# ----------------------------------------------------------------------------- démarrer et reprendre

def test_demarrer_pose_une_question_facile_sans_rien_reveler(client, db_session, formation, banque, entete):
    r = client.post(URL, headers=entete, json={"formation_id": formation.id})
    assert r.status_code == 201, r.text
    entretien = r.json()
    assert entretien["statut"] == "en_cours" and entretien["progression"] == 0
    assert entretien["question_courante"]["ordre"] == 1
    assert entretien["question_courante"]["difficulte"] == "facile"
    assert not CHAMPS_SECRETS & set(entretien["question_courante"])          # rien de secret
    assert db_session.scalars(select(JournalAction).where(
        JournalAction.evenement == "entretien_demarre")).all()[-1].details["session_id"] == entretien["id"]


def test_reprendre_l_entretien_en_cours(client, formation, banque, entete):
    premier = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    _repondre(client, entete, premier)
    r = client.post(URL, headers=entete, json={"formation_id": formation.id})
    assert r.status_code == 200                                            # reprise, pas un nouveau
    assert r.json()["id"] == premier["id"] and r.json()["questions_repondues"] == 1
    assert client.get(f"{URL}/{premier['id']}", headers=entete).json()["question_courante"]["ordre"] == 2


def test_preinscription_obligatoire(client, db_session, formation, banque):
    sans = _entete(_utilisateur(db_session, "sa79.sans@example.com", "candidat"))
    assert client.post(URL, headers=sans, json={"formation_id": formation.id}).status_code == 409


def test_banque_vide_sans_generation(client, formation, entete):
    assert client.post(URL, headers=entete, json={"formation_id": formation.id}).status_code == 409


# ----------------------------------------------------------------------------- dérouler l'entretien

def test_entretien_complet(client, db_session, formation, banque, entete):
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    difficultes = []
    while entretien["statut"] == "en_cours":
        difficultes.append(entretien["question_courante"]["difficulte"])
        r = _repondre(client, entete, entretien, bonne=True)
        assert r.status_code == 200, r.text
        entretien = r.json()

    assert difficultes == ["facile", "facile", "moyen", "moyen", "difficile", "difficile"]
    assert entretien["statut"] == "terminee" and entretien["progression"] == 100
    assert entretien["question_courante"] is None and entretien["date_fin"]
    reponses = db_session.scalars(select(ReponseEntretien).where(
        ReponseEntretien.session_id == entretien["id"])).all()
    assert len({r.question_id for r in reponses}) == 6                    # aucune question répétée
    assert all(r.date_reponse and r.origine == "banque" for r in reponses)
    # Terminé : plus aucune réponse acceptée.
    assert client.post(f"{URL}/{entretien['id']}/reponses", headers=entete,
                       json={"reponse_texte": "encore"}).status_code == 409


@pytest.mark.parametrize("corps", [
    {"reponse_texte": "x", "reponse_option": 1},      # les deux
    {},                                                # aucune
    {"reponse_texte": "   "},                          # texte vide
])
def test_reponse_mal_formee(client, formation, banque, entete, corps):
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    assert client.post(f"{URL}/{entretien['id']}/reponses", headers=entete, json=corps).status_code == 422


def test_reponse_adaptee_au_type_de_question(client, db_session, formation, entete):
    qcm = _question(db_session, formation, "facile", "algorithmique", qcm=True)
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    assert entretien["question_courante"]["enonce"] == qcm.enonce
    url = f"{URL}/{entretien['id']}/reponses"
    assert client.post(url, headers=entete, json={"reponse_texte": "B"}).status_code == 422
    assert client.post(url, headers=entete, json={"reponse_option": 7}).status_code == 422
    assert client.post(url, headers=entete, json={"reponse_option": 1}).status_code == 200


def test_abandon_puis_nouvel_entretien(client, formation, banque, entete):
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    r = client.post(f"{URL}/{entretien['id']}/abandonner", headers=entete)
    assert r.status_code == 200 and r.json()["statut"] == "abandonnee"
    nouveau = client.post(URL, headers=entete, json={"formation_id": formation.id})
    assert nouveau.status_code == 201 and nouveau.json()["id"] != entretien["id"]
    assert len(client.get(URL, headers=entete).json()) == 2


def test_un_candidat_ne_voit_pas_l_entretien_d_un_autre(client, db_session, formation, banque, entete):
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    autre = _entete(_utilisateur(db_session, "sa79.autre@example.com", "candidat"))
    assert client.get(f"{URL}/{entretien['id']}", headers=autre).status_code == 404
    assert client.post(f"{URL}/{entretien['id']}/reponses", headers=autre,
                       json={"reponse_texte": "x"}).status_code == 404


# ----------------------------------------------------------------------------- génération par l'IA

def _faux_llm(monkeypatch, texte=None, erreur=None):
    appels = []

    def appeler(messages):
        appels.append(messages)
        if erreur:
            raise erreur
        return SimpleNamespace(texte=texte, tronquee=False)

    monkeypatch.setattr(es.llm_service, "appeler_llm", appeler)
    return appels


def test_generation_quand_la_banque_manque_d_un_niveau(client, db_session, formation, entete, monkeypatch):
    monkeypatch.setattr(es.settings, "entretien_generation_active", True)
    monkeypatch.setattr(es.settings, "entretien_nb_questions", 2)            # plan : facile, moyen
    _question(db_session, formation, "facile", "motivation")
    appels = _faux_llm(monkeypatch, texte="```json\n" + json.dumps({
        "enonce": "Comment organiseriez-vous un projet en équipe de quatre personnes ?",
        "reponse_reference": "Répartir les rôles, planifier, communiquer régulièrement.",
        "elements_attendus": ["rôles", "planning", "communication"],
        "competence": "Organisation"}) + "\n```")

    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    entretien = _repondre(client, entete, entretien).json()
    assert entretien["question_courante"]["difficulte"] == "moyen"           # aucun « moyen » en banque
    assert entretien["question_courante"]["enonce"].startswith("Comment organiseriez-vous")
    generee = db_session.scalar(select(ReponseEntretien).where(
        ReponseEntretien.session_id == entretien["id"], ReponseEntretien.ordre == 2))
    assert generee.origine == "generee" and generee.question_id is None
    assert generee.reponse_reference.startswith("Répartir") and generee.competence == "organisation"
    demande = json.loads(appels[0][1]["content"])
    assert demande["difficulte"] == "moyen" and demande["formation"] == "Licence test SA-79"


def test_generation_en_echec_niveau_le_plus_proche(client, db_session, formation, entete, monkeypatch):
    monkeypatch.setattr(es.settings, "entretien_generation_active", True)
    monkeypatch.setattr(es.settings, "entretien_nb_questions", 3)            # facile, moyen, difficile
    _question(db_session, formation, "facile", "motivation", enonce="Première question facile ?")
    _question(db_session, formation, "facile", "analyse", enonce="Deuxième question facile ?")
    _faux_llm(monkeypatch, erreur=LLMIndisponible())

    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    entretien = _repondre(client, entete, entretien).json()
    assert entretien["question_courante"]["difficulte"] == "facile"          # repli sur la banque
    entretien = _repondre(client, entete, entretien).json()
    # Plus aucune question possible : l'entretien se termine plus tôt, sans erreur.
    assert entretien["statut"] == "terminee" and entretien["questions_repondues"] == 2


# ----------------------------------------------------------------------------- responsable

def test_responsable_consulte_les_entretiens_de_son_etablissement(client, db_session, etab, formation, banque,
                                                                    entete):
    entretien = client.post(URL, headers=entete, json={"formation_id": formation.id}).json()
    _repondre(client, entete, entretien)
    responsable = _entete(_utilisateur(db_session, "sa79.resp@example.com", "responsable", etab))

    liste = client.get(f"{URL_RESP}?formation_id={formation.id}", headers=responsable).json()
    assert [e["id"] for e in liste] == [entretien["id"]]
    detail = client.get(f"{URL_RESP}/{entretien['id']}", headers=responsable).json()
    assert detail["reponses"][0]["reponse_reference"].startswith("Référence")
    assert detail["reponses"][0]["date_reponse"] is not None

    autre_etab = Etablissement(code="TSA79B", nom="Autre établissement")
    db_session.add(autre_etab)
    db_session.flush()
    autre = _entete(_utilisateur(db_session, "sa79.autre.resp@example.com", "responsable", autre_etab))
    assert client.get(f"{URL_RESP}/{entretien['id']}", headers=autre).status_code == 403
    assert client.get(URL_RESP, headers=autre).json() == []
    assert client.get(URL_RESP, headers=entete).status_code == 403          # un candidat : non