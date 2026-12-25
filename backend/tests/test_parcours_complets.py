"""SA-101 : parcours complets de Smart Campus, de bout en bout par l'API HTTP.

Chaque test enchaîne les vraies routes, avec la vraie base et les vrais services, comme le ferait
l'interface. Seuls les appels à des modèles externes sont remplacés (LLM, embeddings) pour que
les résultats soient reproductibles.

  1. conversation et orientation   4. équivalence
  2. préinscription                5. entretien
  3. réservation d'un rendez-vous  6. modification d'un document puis réindexation
"""
import io
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.roles import Role
from app.core.security import create_access_token
from app.models.action_agent import ActionAgent
from app.models.catalogue import (
    ConditionAdmission, Etablissement, Formation, Matiere, Programme, ProgrammeMatiere, Specialite, Tarif,
)
from app.models.document import ChunkDocument, TacheSynchronisation
from app.models.entretien import QuestionEntretien
from app.models.utilisateur import Preinscription, Utilisateur
from app.services import action_agent_service, comparaison_service, llm_service, passage_service, recherche_service
from app.services import entretien_service
from tests.test_recherche import faux_embeddings

API = "/api/v1"
INFOS_CANDIDAT = {
    "telephone": "+216 20 123 456", "date_naissance": "2003-05-14", "nationalite": "Tunisienne",
    "niveau_etudes": "licence", "diplome_obtenu": "Licence en informatique",
    "etablissement_origine": "ISGI Sfax", "annee_obtention": 2025, "moyenne": "14.75",
}


# ---------------------------------------------------------------------------------- outils communs
def _h(u):
    return {"Authorization": f"Bearer {create_access_token(u.id, u.role)}"}


def _utilisateur(db, role=Role.CANDIDAT, etab=None, prenom="Eya"):
    u = Utilisateur(email=f"p-{uuid4().hex[:10]}@test.local", mot_de_passe_hash="x", role=role, nom="Trabelsi",
                    prenom=prenom, consentement_rgpd=True, telephone="+21620000000",
                    etablissement_id=etab.id if role == Role.RESPONSABLE else None)
    db.add(u)
    db.flush()
    return u


@pytest.fixture
def ecole(db_session):
    """Un établissement propre au test, sa formation publiée complète et deux acteurs."""
    db = db_session
    etab = Etablissement(code=f"P{uuid4().hex[:8]}", nom="Institut des parcours")
    db.add(etab)
    db.flush()
    f = Formation(etablissement_id=etab.id, code=f"PAR-{uuid4().hex[:6]}", nom="Licence en Astronomie parcours",
                  cycle="licence", duree_annees=3, statut_publication="publie",
                  description="Étude des astres et de la cosmologie.", debouches="Astronome, analyste de données")
    db.add(f)
    db.flush()
    db.add_all([
        Specialite(formation_id=f.id, nom="Astrophysique"),
        Tarif(formation_id=f.id, frais_scolarite=Decimal("4800"), devise="TND",
              modalites_paiement="3 tranches", statut_publication="publie"),
        ConditionAdmission(formation_id=f.id, type="moyenne", valeur_min=Decimal("12"),
                           niveau_requis="Baccalauréat", statut_publication="publie"),
        ConditionAdmission(formation_id=f.id, type="dossier", description="Étude du dossier",
                           statut_publication="publie"),
    ])
    db.flush()
    return {"db": db, "etab": etab, "formation": f, "candidat": _utilisateur(db),
            "responsable": _utilisateur(db, Role.RESPONSABLE, etab, "Resp")}


def _preinscription_soumise(client, ecole, candidat=None):
    """Parcours préinscription par l'API : brouillon, informations, soumission."""
    candidat = candidat or ecole["candidat"]
    r = client.post(f"{API}/me/preinscriptions", headers=_h(candidat), json={"formation_id": ecole["formation"].id})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert client.put(f"{API}/me/preinscriptions/{pid}", headers=_h(candidat), json=INFOS_CANDIDAT).status_code == 200
    r = client.post(f"{API}/me/preinscriptions/{pid}/soumettre", headers=_h(candidat), json={"consentement": True})
    assert r.status_code == 200, r.text
    return pid


# ------------------------------------------------------------------ 1. conversation et orientation
def test_parcours_conversation_et_orientation(client, ecole, monkeypatch):
    f = ecole["formation"]

    # le visiteur consulte le catalogue sans compte
    liste = client.get(f"{API}/formations", params={"q": "astronomie"})
    assert f.id in [x["id"] for x in liste.json()]
    fiche = client.get(f"{API}/formations/{f.id}").json()
    assert fiche["tarifs"][0]["modalites_paiement"] == "3 tranches"
    assert {c["type"] for c in fiche["prerequis"]} == {"moyenne", "dossier"}

    # il discute avec l'assistant (le LLM est remplacé, tout le reste est réel)
    appels = []
    monkeypatch.setattr(recherche_service, "generer_embeddings", faux_embeddings)
    monkeypatch.setattr(llm_service, "appeler_llm", lambda messages, *a, **k: (
        appels.append(messages) or llm_service.LLMReponse(
            texte="Voici la réponse.", modele="test", finish_reason="stop",
            tokens_entree=1, tokens_sortie=1, duree_ms=1)))
    token = client.post(f"{API}/sessions").json()["token"]
    visiteur = {"X-Session-Token": token}
    conv = client.post(f"{API}/conversations", headers=visiteur).json()["id"]
    r = client.post(f"{API}/conversations/{conv}/chat", headers=visiteur,
                    json={"contenu": "Bonjour, je suis en terminale bac math, je voudrais de l'astronomie"})
    assert r.status_code == 200, r.text
    assert r.json()["reponse"] and appels

    # la conversation retient le profil annoncé, et l'historique se relit
    memoire = client.get(f"{API}/conversations/{conv}/memoire", headers=visiteur).json()["informations"]
    assert memoire["niveau_scolaire"] == "Terminale" and memoire["section_bac"] == "Mathématiques"
    historique = client.get(f"{API}/conversations/{conv}/messages", headers=visiteur).json()
    assert [m["role"] for m in historique][:2] == ["user", "assistant"]

    # profil incomplet : le service demande la suite
    profil = {"niveau_scolaire": memoire["niveau_scolaire"], "section_bac": memoire["section_bac"]}
    r = client.post(f"{API}/orientation", json=profil).json()
    assert r["complet"] is False and r["question"]
    # profil complet : formations recommandées avec leurs raisons
    r = client.post(f"{API}/orientation", json={**profil, "centres_interet": ["astronomie"],
                                                 "objectif_professionnel": "Licence", "moyenne": 14}).json()
    assert r["complet"] and f.id in [x["formation_id"] for x in r["recommandations"]]
    reco = next(x for x in r["recommandations"] if x["formation_id"] == f.id)
    assert reco["raisons"] and reco["compatibilite"] in {"forte", "moyenne"}


# ------------------------------------------------------------------ 2. préinscription
def test_parcours_preinscription_par_l_interface(client, ecole):
    candidat, f = ecole["candidat"], ecole["formation"]
    pid = _preinscription_soumise(client, ecole)
    suivi = client.get(f"{API}/me/preinscriptions", headers=_h(candidat)).json()
    assert [(p["id"], p["statut"]) for p in suivi] == [(pid, "soumise")]
    assert suivi[0]["champs_manquants"] == [] and suivi[0]["formation_nom"] == f.nom
    # un dossier soumis ne se modifie plus
    assert client.put(f"{API}/me/preinscriptions/{pid}", headers=_h(candidat),
                      json={"moyenne": "10"}).status_code == 409
    # un autre candidat ne voit rien
    autre = _utilisateur(ecole["db"], prenom="Autre")
    assert client.get(f"{API}/me/preinscriptions", headers=_h(autre)).json() == []
    assert client.get(f"{API}/me/preinscriptions/{pid}", headers=_h(autre)).status_code == 404


def test_parcours_preinscription_par_l_agent(client, ecole):
    """L'agent prépare le récapitulatif ; seule la confirmation du candidat écrit le dossier."""
    db, candidat, f = ecole["db"], ecole["candidat"], ecole["formation"]
    from app.models.utilisateur import Conversation
    conv = Conversation(utilisateur_id=candidat.id)
    db.add(conv)
    db.flush()
    nb = lambda: db.scalar(select(func.count()).select_from(Preinscription)                    # noqa: E731
                           .where(Preinscription.utilisateur_id == candidat.id))

    r = action_agent_service.preparer_preinscription(db, candidat, conv.id, f.id, {})
    assert r["statut"] == "collecte" and nb() == 0
    r = action_agent_service.preparer_preinscription(db, candidat, conv.id, None, dict(INFOS_CANDIDAT))
    assert r["statut"] == "a_confirmer" and nb() == 0                    # récapitulatif, rien d'enregistré
    action_id = r["action_id"]

    assert client.post(f"{API}/me/actions/{action_id}/confirmer", headers=_h(candidat), json={}).status_code == 422
    r = client.post(f"{API}/me/actions/{action_id}/confirmer", headers=_h(candidat), json={"consentement": True})
    assert r.status_code == 200, r.text
    assert nb() == 1
    client.post(f"{API}/me/actions/{action_id}/confirmer", headers=_h(candidat), json={"consentement": True})
    assert nb() == 1                                                     # une seconde confirmation n'écrit rien
    assert db.scalar(select(ActionAgent.statut).where(ActionAgent.id == action_id)) in ("executee", "terminee")
    suivi = client.get(f"{API}/me/preinscriptions", headers=_h(candidat)).json()
    assert len(suivi) == 1


# ------------------------------------------------------------------ 3. réservation
def test_parcours_reservation_de_rendez_vous(client, ecole):
    db, resp, cand = ecole["db"], ecole["responsable"], ecole["candidat"]
    pid = _preinscription_soumise(client, ecole)
    debut = datetime.now(timezone.utc) + timedelta(days=2)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S+00:00")                                   # noqa: E731

    c = client.post(f"{API}/responsable/creneaux", headers=_h(resp), json={
        "debut": iso(debut), "fin": iso(debut + timedelta(minutes=30)), "lieu_ou_lien": "Bureau 12"})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]

    dispo = client.get(f"{API}/me/rendez-vous/creneaux", params={"preinscription_id": pid}, headers=_h(cand))
    assert cid in [x["id"] for x in dispo.json()]
    r = client.post(f"{API}/me/rendez-vous", headers=_h(cand), json={"preinscription_id": pid, "creneau_id": cid})
    assert r.status_code == 201, r.text
    rdv_id = r.json()["id"]

    # le créneau est bloqué pour un second candidat, même avec un dossier soumis
    second = _utilisateur(db, prenom="Second")
    pid2 = _preinscription_soumise(client, ecole, second)
    r = client.post(f"{API}/me/rendez-vous", headers=_h(second), json={"preinscription_id": pid2, "creneau_id": cid})
    assert r.status_code == 409
    assert cid not in [x["id"] for x in client.get(
        f"{API}/me/rendez-vous/creneaux", params={"preinscription_id": pid2}, headers=_h(second)).json()]

    # le responsable confirme, le candidat retrouve son rendez-vous confirmé
    assert client.post(f"{API}/responsable/rendez-vous/{rdv_id}/confirmer", headers=_h(resp)).status_code == 200
    mes = client.get(f"{API}/me/rendez-vous", headers=_h(cand)).json()
    assert [(x["id"], x["statut"]) for x in mes] == [(rdv_id, "confirme")]

    # annulation : le créneau est de nouveau libre pour l'autre candidat
    assert client.post(f"{API}/me/rendez-vous/{rdv_id}/annuler", headers=_h(cand)).status_code == 200
    r = client.post(f"{API}/me/rendez-vous", headers=_h(second), json={"preinscription_id": pid2, "creneau_id": cid})
    assert r.status_code == 201, r.text


def test_reservation_sans_preinscription_soumise_refusee(client, ecole):
    resp, cand = ecole["responsable"], ecole["candidat"]
    debut = datetime.now(timezone.utc) + timedelta(days=2)
    cid = client.post(f"{API}/responsable/creneaux", headers=_h(resp), json={
        "debut": debut.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        "fin": (debut + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S+00:00")}).json()["id"]
    brouillon = client.post(f"{API}/me/preinscriptions", headers=_h(cand),
                            json={"formation_id": ecole["formation"].id}).json()["id"]
    r = client.post(f"{API}/me/rendez-vous", headers=_h(cand), json={"preinscription_id": brouillon, "creneau_id": cid})
    assert r.status_code in (409, 422)


# ------------------------------------------------------------------ 4. équivalence
def test_parcours_equivalence(client, ecole, monkeypatch):
    db, cand, resp, etab = ecole["db"], ecole["candidat"], ecole["responsable"], ecole["etab"]
    monkeypatch.setattr(comparaison_service, "_embedder_adapte", faux_embeddings)
    cible = Formation(etablissement_id=etab.id, code=f"ING-{uuid4().hex[:6]}", nom="Cycle ingénieur en informatique",
                      cycle="ingenieur", duree_annees=3, statut_publication="publie")
    db.add(cible)
    db.flush()
    programme = Programme(formation_id=cible.id, nom="Année 1", annee_niveau=1)
    db.add(programme)
    db.flush()
    for code, nom, desc in [("BDD", "Bases de données", "Modèle relationnel, SQL, normalisation"),
                            ("RES", "Réseaux informatiques", "Protocoles TCP IP et routage")]:
        m = Matiere(code=f"{code}-{uuid4().hex[:5]}", nom=nom, description=desc)
        db.add(m)
        db.flush()
        db.add(ProgrammeMatiere(programme_id=programme.id, matiere_id=m.id, credits=Decimal("4")))
    db.flush()

    r = client.post(f"{API}/me/equivalences", headers=_h(cand),
                    json={"formation_id": cible.id, "diplome_origine": "Licence en informatique"})
    assert r.status_code == 201, r.text
    demande = r.json()["id"]
    assert r.json()["statut"] == "en_attente"

    # une analyse sans aucune matière est refusée
    assert client.post(f"{API}/me/equivalences/{demande}/analyse", headers=_h(cand)).status_code == 400

    for intitule, desc in [("Bases de données", "Modèle relationnel, SQL, normalisation"),
                           ("Réseaux informatiques", "Protocoles TCP IP et routage"),
                           ("Poésie arabe", "Étude des textes classiques")]:
        r = client.post(f"{API}/me/equivalences/{demande}/matieres", headers=_h(cand),
                        json={"intitule": intitule, "description": desc, "credits": "4", "note": "14"})
        assert r.status_code == 201, r.text

    r = client.post(f"{API}/me/equivalences/{demande}/analyse", headers=_h(cand))
    assert r.status_code == 201, r.text
    rapport = r.json()
    assert rapport["statut"] == "a_examiner" and float(rapport["taux_indicatif"]) > 0
    assert len(rapport["correspondances"]) == 2                         # une ligne par matière officielle
    assert sum(1 for c in rapport["correspondances"] if c["matiere_candidat_id"]) == 2   # reliées au dossier
    # le candidat voit un rapport indicatif, pas une décision
    assert client.get(f"{API}/me/equivalences/{demande}", headers=_h(cand)).json()["statut"] == "en_cours"

    # le responsable de l'établissement examine puis décide
    a_examiner = client.get(f"{API}/responsable/equivalences", headers=_h(resp)).json()
    assert demande in [x["demande_id"] for x in a_examiner]
    r = client.post(f"{API}/responsable/equivalences/{demande}/decision", headers=_h(resp),
                    json={"decision": "valide", "commentaire": "Matières couvertes."})
    assert r.status_code == 200, r.text
    assert r.json()["statut"] == "valide"
    final = client.get(f"{API}/me/equivalences/{demande}/rapport", headers=_h(cand)).json()
    assert final["statut"] == "valide" and final["commentaire_decision"] == "Matières couvertes."
    assert client.get(f"{API}/me/equivalences/{demande}", headers=_h(cand)).json()["statut"] != "en_attente"
    # un autre candidat n'a aucun accès
    assert client.get(f"{API}/me/equivalences/{demande}", headers=_h(_utilisateur(db, prenom="X"))).status_code == 404


# ------------------------------------------------------------------ 5. entretien
def test_parcours_entretien_et_rapport(client, ecole, monkeypatch):
    db, cand, resp, f = ecole["db"], ecole["candidat"], ecole["responsable"], ecole["formation"]
    monkeypatch.setattr(entretien_service.settings, "entretien_nb_questions", 6)
    monkeypatch.setattr(entretien_service.settings, "entretien_generation_active", False)
    for difficulte in ("facile", "facile", "moyen", "moyen", "difficile", "difficile"):
        db.add(QuestionEntretien(
            formation_id=f.id, enonce=f"Question {difficulte} {uuid4().hex[:5]} ?", type_question="choix_multiple",
            options=["A", "B", "C"], bonne_option=1, reponse_reference="B", elements_attendus=[],
            competence=f"comp-{uuid4().hex[:4]}", difficulte=difficulte, points=1))
    db.flush()

    # sans préinscription soumise, pas d'entretien
    assert client.post(f"{API}/me/entretiens", headers=_h(cand), json={"formation_id": f.id}).status_code == 409
    _preinscription_soumise(client, ecole)

    r = client.post(f"{API}/me/entretiens", headers=_h(cand), json={"formation_id": f.id})
    assert r.status_code == 201, r.text
    entretien = r.json()
    for secret in ("bonne_option", "reponse_reference", "elements_attendus"):
        assert secret not in entretien["question_courante"]
    # le rapport n'existe pas tant que l'entretien n'est pas terminé
    assert client.get(f"{API}/me/entretiens/{entretien['id']}/rapport", headers=_h(cand)).status_code in (404, 409)

    while entretien["statut"] == "en_cours":
        r = client.post(f"{API}/me/entretiens/{entretien['id']}/reponses", headers=_h(cand),
                        json={"reponse_option": 1})
        assert r.status_code == 200, r.text
        entretien = r.json()
    assert entretien["statut"] == "terminee" and entretien["progression"] == 100

    rapport = client.get(f"{API}/me/entretiens/{entretien['id']}/rapport", headers=_h(cand))
    assert rapport.status_code == 200, rapport.text
    assert rapport.json()["niveau"] in {"bon", "excellent"}              # toutes les réponses sont justes
    assert "reponses" not in rapport.json()                              # pas le détail pour le candidat

    # le responsable de l'établissement voit l'entretien et son évaluation détaillée
    liste = client.get(f"{API}/responsable/entretiens", params={"formation_id": f.id}, headers=_h(resp)).json()
    assert entretien["id"] in [e["id"] for e in liste]
    ev = client.get(f"{API}/responsable/entretiens/{entretien['id']}/evaluation", headers=_h(resp))
    assert ev.status_code == 200, ev.text
    # un autre candidat ne peut ni voir l'entretien ni son rapport
    autre = _utilisateur(db, prenom="Autre")
    assert client.get(f"{API}/me/entretiens/{entretien['id']}", headers=_h(autre)).status_code == 404
    assert client.get(f"{API}/me/entretiens/{entretien['id']}/rapport", headers=_h(autre)).status_code == 404


# ------------------------------------------------------------------ 6. document modifié puis réindexé
@pytest.fixture
def indexation(monkeypatch, tmp_path, db_session):
    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))
    monkeypatch.setattr(passage_service, "generer_embeddings", faux_embeddings)
    monkeypatch.setattr(recherche_service, "generer_embeddings", faux_embeddings)
    db_session.query(TacheSynchronisation).filter(
        TacheSynchronisation.statut.in_(["en_attente", "echec", "en_cours"])
    ).update({TacheSynchronisation.statut: "termine"}, synchronize_session=False)
    db_session.flush()


def _fichier(texte, nom="doc.txt"):
    return {"fichier": (nom, io.BytesIO(texte.encode()), "text/plain")}


def test_parcours_modification_de_document_et_reindexation(client, ecole, indexation):
    db, resp, etab = ecole["db"], ecole["responsable"], ecole["etab"]
    h = _h(resp)
    ancien = "Les frais de scolarité du cycle préparatoire sont de 5800 TND par an."
    nouveau = "Les frais de scolarité du cycle préparatoire sont de 6200 TND par an."
    question = "frais de scolarité du cycle préparatoire"
    textes = lambda: " ".join(p["texte"] for p in client.get(                                 # noqa: E731
        f"{API}/recherche", params={"q": question}, headers=h).json())

    # 1. le responsable ajoute et publie le document, puis la file d'indexation le traite
    r = client.post(f"{API}/documents", headers=h, files=_fichier(ancien),
                    data={"titre": "Frais de scolarité", "type_document": "brochure"})
    assert r.status_code == 201, r.text
    doc = r.json()["id"]
    assert client.post(f"{API}/documents/{doc}/publier", headers=h).status_code == 200
    bilans = client.post(f"{API}/documents/indexation", headers=h).json()
    assert bilans and bilans[0]["statut"] == "termine"
    assert "5800" in textes()

    # 2. il dépose une nouvelle version : l'ancienne n'est déjà plus servie
    r = client.post(f"{API}/documents/{doc}/versions", headers=h, files=_fichier(nouveau, "v2.txt"),
                    data={"commentaire": "Nouveaux tarifs"})
    assert r.status_code == 201, r.text
    assert "5800" not in textes()
    etat = client.get(f"{API}/synchronisation/etat", headers=h).json()
    assert etat                                                         # la tâche de mise à jour est visible

    # 3. après la réindexation, seule la nouvelle version répond
    bilans = client.post(f"{API}/documents/indexation", headers=h).json()
    assert bilans and all(b["statut"] == "termine" for b in bilans)
    trouve = textes()
    assert "6200" in trouve and "5800" not in trouve

    # 4. l'historique garde les deux versions, une seule est courante
    historique = client.get(f"{API}/documents/{doc}/historique", headers=h).json()
    assert len(historique) >= 2
    courantes = db.scalar(select(func.count()).select_from(ChunkDocument).where(
        ChunkDocument.modele_embedding == settings.embedding_model))
    assert courantes > 0

    # 5. le document retiré disparaît de la recherche
    assert client.post(f"{API}/documents/{doc}/retirer", headers=h).status_code == 200
    assert "6200" not in textes()
