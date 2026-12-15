"""Tests de la banque de questions et des critères de l'entretien (SA-78)."""

import pytest
from sqlalchemy import select, text

from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation
from app.models.entretien import CritereEvaluation, QuestionEntretien
from app.models.journal_action import JournalAction
from app.models.utilisateur import Utilisateur
from scripts.seed_entretien import charger

URL = "/api/v1/responsable/entretien"


# ----------------------------------------------------------------------------- données de test

def _etablissement(db, code):
    etab = Etablissement(code=code, nom=f"Établissement {code}")
    db.add(etab)
    db.flush()
    return etab


def _utilisateur(db, email, role, etablissement=None):
    user = Utilisateur(email=email, mot_de_passe_hash="x", role=role, nom="Test", prenom="SA78",
                       etablissement_id=etablissement.id if etablissement else None)
    db.add(user)
    db.flush()
    return user


def _entete(user):
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


@pytest.fixture
def etab_a(db_session):
    return _etablissement(db_session, "TSA78A")


@pytest.fixture
def formation(db_session, etab_a):
    f = Formation(etablissement_id=etab_a.id, code="TSA78-LIC", nom="Licence test SA-78",
                  cycle="licence", duree_annees=3, statut_publication="publie")
    db_session.add(f)
    db_session.flush()
    return f


@pytest.fixture
def responsable(db_session, etab_a):
    return _entete(_utilisateur(db_session, "sa78.resp@example.com", "responsable", etab_a))


@pytest.fixture
def autre_responsable(db_session):
    etab_b = _etablissement(db_session, "TSA78B")
    return _entete(_utilisateur(db_session, "sa78.autre@example.com", "responsable", etab_b))


QUESTION_OUVERTE = {
    "enonce": "Qu'est-ce qu'un algorithme ? Donnez un exemple.",
    "reponse_reference": "Une suite finie d'instructions qui résout un problème.",
    "elements_attendus": ["suite d'instructions", "finie"],
    "competence": "  Algorithmique ",
    "difficulte": "facile",
    "points": 2,
}

QUESTION_QCM = {
    "enonce": "Quelle structure suit le principe premier entré, premier sorti ?",
    "type_question": "choix_multiple",
    "options": ["Une pile", "Une file", "Un arbre"],
    "bonne_option": 1,
    "reponse_reference": "La file (FIFO).",
    "competence": "structures de données",
    "difficulte": "moyen",
}


def _creer(client, formation, entete, corps):
    return client.post(f"{URL}/formations/{formation.id}/questions", headers=entete, json=corps)


# ----------------------------------------------------------------------------- questions

def test_creer_question_ouverte(client, db_session, formation, responsable):
    r = _creer(client, formation, responsable, QUESTION_OUVERTE)
    assert r.status_code == 201, r.text
    corps = r.json()
    assert corps["competence"] == "algorithmique"                 # normalisée
    assert corps["reponse_reference"].startswith("Une suite finie")
    assert corps["options"] is None and corps["actif"] is True
    # None est un vrai NULL SQL (et non le JSON « null ») : la contrainte de cohérence tient.
    assert db_session.scalar(text("SELECT options IS NULL FROM question_entretien WHERE id = :i"),
                             {"i": corps["id"]}) is True
    journal = db_session.scalars(select(JournalAction).where(
        JournalAction.evenement == "entretien_question_creee")).all()
    assert journal[-1].details["question_id"] == corps["id"]


def test_creer_question_a_choix_multiple(client, formation, responsable):
    r = _creer(client, formation, responsable, QUESTION_QCM)
    assert r.status_code == 201, r.text
    assert r.json()["options"] == ["Une pile", "Une file", "Un arbre"] and r.json()["bonne_option"] == 1


@pytest.mark.parametrize("modification", [
    {"bonne_option": 3},                                       # hors des options
    {"options": ["Une pile", "une pile", "Un arbre"]},         # options en double
    {"options": ["Une seule"], "bonne_option": 0},             # moins de 2 options
    {"bonne_option": None},                                    # bonne option manquante
])
def test_question_a_choix_multiple_incoherente(client, formation, responsable, modification):
    assert _creer(client, formation, responsable, QUESTION_QCM | modification).status_code == 422


def test_question_ouverte_sans_options(client, formation, responsable):
    corps = QUESTION_OUVERTE | {"options": ["A", "B"], "bonne_option": 0}
    assert _creer(client, formation, responsable, corps).status_code == 422


def test_difficulte_inconnue(client, formation, responsable):
    assert _creer(client, formation, responsable, QUESTION_OUVERTE | {"difficulte": "extreme"}).status_code == 422


def test_lister_filtrer_et_desactiver(client, formation, responsable):
    q1 = _creer(client, formation, responsable, QUESTION_OUVERTE).json()
    _creer(client, formation, responsable, QUESTION_QCM)

    base = f"{URL}/formations/{formation.id}/questions"
    assert len(client.get(base, headers=responsable).json()) == 2
    assert [q["id"] for q in client.get(f"{base}?difficulte=facile", headers=responsable).json()] == [q1["id"]]
    assert len(client.get(f"{base}?competence=Algorithmique", headers=responsable).json()) == 1

    assert client.delete(f"{URL}/questions/{q1['id']}", headers=responsable).status_code == 204
    assert len(client.get(base, headers=responsable).json()) == 1                  # désactivée
    assert len(client.get(f"{base}?inclure_inactives=true", headers=responsable).json()) == 2   # jamais supprimée


def test_modifier_question_revalidee_en_entier(client, formation, responsable):
    q = _creer(client, formation, responsable, QUESTION_OUVERTE).json()
    url = f"{URL}/questions/{q['id']}"

    r = client.patch(url, headers=responsable, json={"difficulte": "difficile", "points": 3})
    assert r.status_code == 200 and r.json()["difficulte"] == "difficile" and r.json()["enonce"] == q["enonce"]

    # Devenir une question à choix multiple sans options : refusé.
    assert client.patch(url, headers=responsable, json={"type_question": "choix_multiple"}).status_code == 422
    r = client.patch(url, headers=responsable,
                     json={"type_question": "choix_multiple", "options": ["Oui", "Non"], "bonne_option": 0})
    assert r.status_code == 200 and r.json()["options"] == ["Oui", "Non"]
    # Redevenir ouverte : les options sont effacées.
    r = client.patch(url, headers=responsable, json={"type_question": "ouverte"})
    assert r.status_code == 200 and r.json()["options"] is None and r.json()["bonne_option"] is None


# ----------------------------------------------------------------------------- droits

def test_droits(client, db_session, formation, responsable, autre_responsable):
    q = _creer(client, formation, responsable, QUESTION_OUVERTE).json()
    candidat = _entete(_utilisateur(db_session, "sa78.candidat@example.com", "candidat"))

    assert client.get(f"{URL}/formations/{formation.id}/questions").status_code == 401
    assert client.get(f"{URL}/formations/{formation.id}/questions", headers=candidat).status_code == 403
    # Un responsable d'un autre établissement ne voit ni ne modifie la banque.
    assert client.get(f"{URL}/formations/{formation.id}/questions", headers=autre_responsable).status_code == 403
    assert client.get(f"{URL}/questions/{q['id']}", headers=autre_responsable).status_code == 403
    assert client.patch(f"{URL}/questions/{q['id']}", headers=autre_responsable,
                        json={"points": 5}).status_code == 403
    assert client.get(f"{URL}/formations/999999/questions", headers=responsable).status_code == 404
    assert client.get(f"{URL}/questions/999999", headers=responsable).status_code == 404


# ----------------------------------------------------------------------------- critères et état

def test_criteres(client, formation, responsable):
    base = f"{URL}/formations/{formation.id}/criteres"
    r = client.post(base, headers=responsable,
                    json={"nom": "Exactitude", "description": "Notions justes.", "poids": 60})
    assert r.status_code == 201 and r.json()["note_max"] == 5
    assert client.post(base, headers=responsable,
                       json={"nom": "Exactitude", "description": "Doublon.", "poids": 10}).status_code == 409
    assert client.post(base, headers=responsable,
                       json={"nom": "Trop lourd", "description": "Poids invalide.", "poids": 150}).status_code == 422

    critere = r.json()
    r = client.patch(f"{URL}/criteres/{critere['id']}", headers=responsable, json={"poids": 70})
    assert r.status_code == 200 and float(r.json()["poids"]) == 70
    assert client.delete(f"{URL}/criteres/{critere['id']}", headers=responsable).status_code == 204
    assert client.get(base, headers=responsable).json() == []


def test_resume_banque_prete(client, formation, responsable):
    resume = f"{URL}/formations/{formation.id}/resume"
    etat = client.get(resume, headers=responsable).json()
    assert etat["prete"] is False and len(etat["problemes"]) == 4      # 3 difficultés + aucun critère

    for difficulte in ("facile", "moyen", "difficile"):
        _creer(client, formation, responsable, QUESTION_OUVERTE | {
            "enonce": f"Question de niveau {difficulte} pour le test.", "difficulte": difficulte})
    critere = client.post(f"{URL}/formations/{formation.id}/criteres", headers=responsable,
                          json={"nom": "Exactitude", "description": "Notions justes.", "poids": 60}).json()
    etat = client.get(resume, headers=responsable).json()
    assert etat["par_difficulte"] == {"facile": 1, "moyen": 1, "difficile": 1}
    assert etat["prete"] is False and "60" in etat["problemes"][0]      # poids ≠ 100

    client.patch(f"{URL}/criteres/{critere['id']}", headers=responsable, json={"poids": 100})
    etat = client.get(resume, headers=responsable).json()
    assert etat["prete"] is True and etat["problemes"] == []


# ----------------------------------------------------------------------------- banque initiale

def test_banque_initiale_idempotente(db_session, formation):
    donnees = {
        "criteres_par_defaut": [
            {"nom": "Exactitude", "description": "Notions justes.", "poids": 60},
            {"nom": "Clarté", "description": "Réponse structurée.", "poids": 40},
        ],
        "questions_communes": [QUESTION_OUVERTE | {"enonce": "Pourquoi cette formation vous intéresse-t-elle ?"}],
        "formations": {"TSA78-LIC": [QUESTION_QCM], "CODE-INEXISTANT": [QUESTION_OUVERTE]},
    }
    bilan = charger(db_session, donnees)
    assert bilan == {"formations": 1, "questions": 2, "criteres": 2, "ignorees": ["CODE-INEXISTANT"]}
    assert charger(db_session, donnees)["questions"] == 0                       # rien en double
    assert db_session.scalar(select(CritereEvaluation.nom).where(
        CritereEvaluation.formation_id == formation.id, CritereEvaluation.nom == "Clarté")) == "Clarté"
    assert len(db_session.scalars(select(QuestionEntretien).where(
        QuestionEntretien.formation_id == formation.id)).all()) == 2