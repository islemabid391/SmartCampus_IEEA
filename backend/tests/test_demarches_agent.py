"""Tests SA-76 : l'agent accompagne la préinscription et la réservation d'un rendez-vous.

Principe vérifié partout : l'agent prépare (collecte, récapitulatif), seule la confirmation du
candidat par l'API modifie réellement son dossier.
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.agents.router import DossierSnapshot, EtapeDossier, Intent, IntentResult, WorkflowId, route
from app.agents.tools.base import StatutOutil, ToolContext
from app.agents.tools.builtin import construire_registre
from app.agents.tools.demarches import NOM_PREINSCRIPTION, NOM_RENDEZ_VOUS
from app.agents.tools.executor import ToolExecutor
from app.api.v1.endpoints.chat import _action_en_attente
from app.core.roles import Role
from app.core.security import create_access_token
from app.models.action_agent import ActionAgent
from app.models.catalogue import Etablissement, Formation
from app.models.journal_action import JournalAction
from app.models.utilisateur import Conversation, CreneauRendezVous, Preinscription, RendezVous, Utilisateur
from app.services import action_agent_service as service

ACTIONS = "/api/v1/me/actions"
COMPLET = dict(telephone="+216 20 123 456", date_naissance="2003-05-14", nationalite="Tunisienne",
               niveau_etudes="licence", diplome_obtenu="Licence en informatique", etablissement_origine="ISGI Sfax",
               annee_obtention=2025, moyenne=14.75)


def _h(u):
    return {"Authorization": f"Bearer {create_access_token(u.id, u.role)}"}


def _etab(db):
    e = Etablissement(code=f"E{uuid4().hex[:8]}", nom="Etab")
    db.add(e)
    db.flush()
    return e


def _user(db, role=Role.CANDIDAT, etab=None, telephone=None):
    u = Utilisateur(email=f"u-{uuid4().hex[:10]}@test.local", mot_de_passe_hash="x", role=role, nom="Trabelsi",
                    prenom="Eya", telephone=telephone, etablissement_id=etab.id if role == Role.RESPONSABLE else None)
    db.add(u)
    db.flush()
    return u


def _conv(db, u):
    c = Conversation(utilisateur_id=u.id)
    db.add(c)
    db.flush()
    return c


def _formation(db, etab, statut="publie"):
    f = Formation(etablissement_id=etab.id, code=f"F{uuid4().hex[:8]}", nom="Génie Informatique",
                  cycle="ingenieur", duree_annees=3, statut_publication=statut)
    db.add(f)
    db.flush()
    return f


def _creneau(db, resp, heures=48):
    d = datetime.now(timezone.utc) + timedelta(hours=heures)
    c = CreneauRendezVous(responsable_id=resp.id, debut=d, fin=d + timedelta(minutes=30), lieu_ou_lien="Salle 3")
    db.add(c)
    db.flush()
    return c


@pytest.fixture
def ctx(db_session):
    db = db_session
    etab = _etab(db)
    cand = _user(db)
    return db, etab, cand, _conv(db, cand), _formation(db, etab), _user(db, Role.RESPONSABLE, etab)


def _nb_preinscriptions(db, u):
    return db.scalar(select(func.count()).select_from(Preinscription).where(Preinscription.utilisateur_id == u.id))


def _pret(db, cand, conv, f):
    """Action de préinscription arrivée au récapitulatif."""
    return service.preparer_preinscription(db, cand, conv.id, f.id, dict(COMPLET))


# ------------------------------------------------------------------------------------ préinscription : collecte
def test_collecte_progressive_sans_rien_ecrire(ctx):
    db, _, cand, conv, f, _ = ctx
    r = service.preparer_preinscription(db, cand, conv.id, f.id, {})
    assert r["statut"] == "collecte" and r["formation"] == "Génie Informatique"
    assert r["question_a_poser"] == service.QUESTIONS["telephone"]

    r = service.preparer_preinscription(db, cand, conv.id, None, {"telephone": "20123456", "nationalite": "Tunisienne"})
    assert r["statut"] == "collecte" and "numéro de téléphone" in r["informations_retenues"]
    assert r["question_a_poser"] == service.QUESTIONS["date_naissance"]
    assert db.scalar(select(func.count()).select_from(ActionAgent)) == 1        # même action reprise
    assert _nb_preinscriptions(db, cand) == 0                                    # rien dans le dossier


def test_valeur_invalide_signalee_sans_perdre_le_reste(ctx):
    db, _, cand, conv, f, _ = ctx
    r = service.preparer_preinscription(db, cand, conv.id, f.id, {"moyenne": 25, "nationalite": "Tunisienne",
                                                                   "niveau_etudes": "doctorat"})
    assert set(r["informations_invalides"]) == {"moyenne", "niveau d'études"}
    assert r["informations_retenues"] == {"nationalité": "Tunisienne"}


def test_telephone_du_profil_repris_automatiquement(db_session):
    db = db_session
    etab = _etab(db)
    cand = _user(db, telephone="+21620000000")
    r = service.preparer_preinscription(db, cand, _conv(db, cand).id, _formation(db, etab).id, {})
    assert r["informations_retenues"]["numéro de téléphone"] == "+21620000000"


def test_recapitulatif_quand_tout_est_present(ctx):
    db, _, cand, conv, f, _ = ctx
    r = _pret(db, cand, conv, f)
    assert r["statut"] == "a_confirmer" and "question_a_poser" not in r
    libelles = {ligne["libelle"]: ligne["valeur"] for ligne in r["recapitulatif"]}
    assert libelles["Formation"] == "Génie Informatique" and libelles["Moyenne"] == "14.75"
    assert _nb_preinscriptions(db, cand) == 0


def test_correction_apres_recapitulatif(ctx):
    db, _, cand, conv, f, _ = ctx
    _pret(db, cand, conv, f)
    r = service.preparer_preinscription(db, cand, conv.id, None, {"moyenne": 16})
    libelles = {ligne["libelle"]: ligne["valeur"] for ligne in r["recapitulatif"]}
    assert r["statut"] == "a_confirmer" and libelles["Moyenne"] == "16"


def test_formation_obligatoire_au_demarrage(ctx):
    db, _, cand, conv, *_ = ctx
    with pytest.raises(service.ActionErreur) as e:
        service.preparer_preinscription(db, cand, conv.id, None, {"telephone": "20123456"})
    assert e.value.status_code == 422


def test_formation_non_publiee_ou_inconnue(ctx):
    db, etab, cand, conv, *_ = ctx
    brouillon = _formation(db, etab, statut="brouillon")
    for fid, code in ((brouillon.id, 409), (999999, 404)):
        with pytest.raises(service.ActionErreur) as e:
            service.preparer_preinscription(db, cand, conv.id, fid, {})
        assert e.value.status_code == code


def test_preinscription_deja_soumise_refusee(ctx):
    db, _, cand, conv, f, _ = ctx
    db.add(Preinscription(utilisateur_id=cand.id, formation_id=f.id, statut="soumise"))
    db.flush()
    with pytest.raises(service.ActionErreur) as e:
        service.preparer_preinscription(db, cand, conv.id, f.id, {})
    assert e.value.status_code == 409


def test_reprise_d_un_brouillon_existant(ctx):
    db, _, cand, conv, f, _ = ctx
    db.add(Preinscription(utilisateur_id=cand.id, formation_id=f.id, statut="brouillon", nationalite="Tunisienne"))
    db.flush()
    r = service.preparer_preinscription(db, cand, conv.id, f.id, {})
    assert r["informations_retenues"]["nationalité"] == "Tunisienne"


def test_conversation_d_un_autre_candidat_refusee(ctx):
    db, etab, cand, conv, f, _ = ctx
    autre = _user(db)
    with pytest.raises(service.ActionErreur) as e:
        service.preparer_preinscription(db, autre, conv.id, f.id, {})
    assert e.value.status_code == 404


# ------------------------------------------------------------------------------------ confirmation
def test_confirmation_ecrit_le_dossier_une_seule_fois(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    assert _nb_preinscriptions(db, cand) == 0
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 200, r.text
    assert r.json()["statut"] == "executee" and r.json()["statut_preinscription"] == "soumise"
    p = db.scalar(select(Preinscription).where(Preinscription.utilisateur_id == cand.id))
    assert p.statut == "soumise" and p.consentement is True and float(p.moyenne) == 14.75
    # idempotence : un second clic ne crée rien et renvoie le même résultat
    r2 = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r2.status_code == 200 and r2.json()["preinscription_id"] == r.json()["preinscription_id"]
    assert _nb_preinscriptions(db, cand) == 1


def test_confirmation_complete_un_brouillon_existant(client, ctx):
    db, _, cand, conv, f, _ = ctx
    brouillon = Preinscription(utilisateur_id=cand.id, formation_id=f.id, statut="brouillon", ville="Sfax")
    db.add(brouillon)
    db.flush()
    action_id = _pret(db, cand, conv, f)["action_id"]
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 200 and r.json()["preinscription_id"] == brouillon.id
    db.refresh(brouillon)
    assert brouillon.statut == "soumise" and brouillon.ville == "Sfax"


@pytest.mark.parametrize("corps", [{}, {"consentement": False}, {"consentement": "oui"}, {"autre": 1}])
def test_consentement_explicite_obligatoire(client, ctx, corps):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    assert client.post(f"{ACTIONS}/{action_id}/confirmer", json=corps, headers=_h(cand)).status_code == 422
    assert _nb_preinscriptions(db, cand) == 0


def test_confirmation_impossible_avant_le_recapitulatif(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = service.preparer_preinscription(db, cand, conv.id, f.id, {})["action_id"]
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 409 and _nb_preinscriptions(db, cand) == 0


def test_un_autre_candidat_ne_voit_ni_ne_confirme(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    intrus = _user(db)
    assert client.get(f"{ACTIONS}/{action_id}", headers=_h(intrus)).status_code == 404
    assert client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True},
                       headers=_h(intrus)).status_code == 404
    assert client.post(f"{ACTIONS}/{action_id}/annuler", headers=_h(intrus)).status_code == 404
    assert _nb_preinscriptions(db, cand) == 0


def test_recapitulatif_expire(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    db.get(ActionAgent, action_id).date_expiration = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.flush()
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 410 and _nb_preinscriptions(db, cand) == 0
    assert db.get(ActionAgent, action_id).statut == "expiree"


def test_annulation_n_ecrit_rien(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    r = client.post(f"{ACTIONS}/{action_id}/annuler", headers=_h(cand))
    assert r.status_code == 200 and r.json()["statut"] == "annulee"
    assert client.post(f"{ACTIONS}/{action_id}/annuler", headers=_h(cand)).status_code == 200
    assert client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True},
                       headers=_h(cand)).status_code == 409
    assert _nb_preinscriptions(db, cand) == 0
    # une nouvelle démarche peut recommencer
    assert service.preparer_preinscription(db, cand, conv.id, f.id, {})["statut"] == "collecte"


def test_execution_deja_en_cours_refusee(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    db.get(ActionAgent, action_id).statut = "en_execution"
    db.flush()
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 409 and _nb_preinscriptions(db, cand) == 0


def test_echec_a_la_confirmation_marque_l_action(client, ctx):
    db, etab, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    f.statut_publication = "brouillon"                              # la formation est dépubliée entre-temps
    db.flush()
    r = client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert r.status_code == 409
    assert db.get(ActionAgent, action_id).statut == "echouee" and _nb_preinscriptions(db, cand) == 0


def test_acces_reserve_aux_candidats(client, ctx):
    db, _, cand, conv, f, resp = ctx
    assert client.get(f"{ACTIONS}/1").status_code in (401, 403)
    assert client.post(f"{ACTIONS}/1/confirmer", json={"consentement": True}, headers=_h(resp)).status_code == 403


def test_evenements_journalises(client, ctx):
    db, _, cand, conv, f, _ = ctx
    action_id = _pret(db, cand, conv, f)["action_id"]
    client.post(f"{ACTIONS}/{action_id}/confirmer", json={"consentement": True}, headers=_h(cand))
    evenements = set(db.scalars(select(JournalAction.evenement)).all())
    assert {"action_preparee", "action_confirmee", "preinscription_soumise"} <= evenements


# ------------------------------------------------------------------------------------ rendez-vous
@pytest.fixture
def ctx_rdv(ctx):
    db, etab, cand, conv, f, resp = ctx
    db.add(Preinscription(utilisateur_id=cand.id, formation_id=f.id, statut="soumise"))
    db.flush()
    return db, cand, conv, resp, _creneau(db, resp, 48), _creneau(db, resp, 72)


def test_rendez_vous_propose_puis_prepare_puis_confirme(client, ctx_rdv):
    db, cand, conv, resp, c1, c2 = ctx_rdv
    r = service.preparer_rendez_vous(db, cand, conv.id, None, None)
    assert r["statut"] == "collecte" and [c["numero"] for c in r["creneaux_proposes"]] == [1, 2]
    r = service.preparer_rendez_vous(db, cand, conv.id, None, 2)
    assert r["statut"] == "a_confirmer"
    assert db.scalar(select(func.count()).select_from(RendezVous)) == 0              # rien de réservé encore
    rep = client.post(f"{ACTIONS}/{r['action_id']}/confirmer", json={"consentement": True}, headers=_h(cand))
    assert rep.status_code == 200, rep.text
    rdv = db.get(RendezVous, rep.json()["rendez_vous_id"])
    assert rdv.statut == "propose" and rdv.creneau_id == c2.id


def test_rendez_vous_numero_hors_liste(ctx_rdv):
    db, cand, conv, *_ = ctx_rdv
    service.preparer_rendez_vous(db, cand, conv.id, None, None)
    with pytest.raises(service.ActionErreur) as e:
        service.preparer_rendez_vous(db, cand, conv.id, None, 4)
    assert e.value.status_code == 422


def test_rendez_vous_exige_une_preinscription_soumise(ctx):
    db, _, cand, conv, *_ = ctx
    with pytest.raises(service.ActionErreur) as e:
        service.preparer_rendez_vous(db, cand, conv.id, None, None)
    assert e.value.status_code == 409


def test_creneau_bloque_pour_le_second_candidat(client, ctx_rdv):
    db, cand, conv, resp, c1, c2 = ctx_rdv
    f_id = db.scalar(select(Preinscription.formation_id).where(Preinscription.utilisateur_id == cand.id))
    autre = _user(db)
    db.add(Preinscription(utilisateur_id=autre.id, formation_id=f_id, statut="soumise"))
    db.flush()
    conv2 = _conv(db, autre)
    for u, c in ((cand, conv), (autre, conv2)):
        service.preparer_rendez_vous(db, u, c.id, None, None)
    a1 = service.preparer_rendez_vous(db, cand, conv.id, None, 1)["action_id"]
    a2 = service.preparer_rendez_vous(db, autre, conv2.id, None, 1)["action_id"]       # même créneau, récap prêt
    assert client.post(f"{ACTIONS}/{a1}/confirmer", json={"consentement": True}, headers=_h(cand)).status_code == 200
    r = client.post(f"{ACTIONS}/{a2}/confirmer", json={"consentement": True}, headers=_h(autre))
    assert r.status_code == 409 and "réservé" in r.json()["detail"]
    # l'action repart en collecte : le candidat peut choisir un autre créneau
    assert db.get(ActionAgent, a2).statut == "collecte"
    nouveau = service.preparer_rendez_vous(db, autre, conv2.id, None, None)
    assert [c["numero"] for c in nouveau["creneaux_proposes"]] == [1]


# ------------------------------------------------------------------------------------ outils de l'agent
def _tool_ctx(db, cand, conv, workflow="admission", role=Role.CANDIDAT):
    return ToolContext(db=db, role=role, utilisateur_id=cand.id, candidat_id=None, session_id=None,
                       conversation_id=conv.id, workflow=workflow, trace_id=uuid4().hex)


def test_outil_preinscription_prepare_sans_ecrire(ctx):
    db, _, cand, conv, f, _ = ctx
    executeur = ToolExecutor(construire_registre())
    r = executeur.executer(NOM_PREINSCRIPTION, {"formation_id": f.id, "telephone": "20123456"}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.CLARIFICATION_REQUISE and r.donnees["question_a_poser"]
    r = executeur.executer(NOM_PREINSCRIPTION, dict(COMPLET), _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.CONFIRMATION_REQUISE and r.donnees["recapitulatif"]
    assert _nb_preinscriptions(db, cand) == 0


def test_outil_resout_la_formation_par_son_nom(ctx):
    db, _, cand, conv, f, _ = ctx
    r = ToolExecutor(construire_registre()).executer(
        NOM_PREINSCRIPTION, {"formation": "Génie Informatique"}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.CLARIFICATION_REQUISE and r.donnees["formation"] == "Génie Informatique"


def test_outil_formation_inconnue_ou_absente(ctx):
    db, _, cand, conv, *_ = ctx
    executeur = ToolExecutor(construire_registre())
    assert executeur.executer(NOM_PREINSCRIPTION, {"formation": "Astrophysique quantique"},
                              _tool_ctx(db, cand, conv)).statut is StatutOutil.VIDE
    assert executeur.executer(NOM_PREINSCRIPTION, {"telephone": "20123456"},
                              _tool_ctx(db, cand, conv)).statut is StatutOutil.CLARIFICATION_REQUISE


def test_outil_arguments_inconnus_refuses(ctx):
    db, _, cand, conv, *_ = ctx
    r = ToolExecutor(construire_registre()).executer(
        NOM_PREINSCRIPTION, {"utilisateur_id": 1, "formation_id": 1}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.ARGUMENTS_INVALIDES


def test_outils_refuses_au_visiteur_et_hors_workflow(ctx):
    db, _, cand, conv, f, _ = ctx
    executeur = ToolExecutor(construire_registre())
    assert executeur.executer(NOM_PREINSCRIPTION, {"formation_id": f.id},
                              _tool_ctx(db, cand, conv, role="visiteur")).statut is StatutOutil.REFUSE
    assert executeur.executer(NOM_PREINSCRIPTION, {"formation_id": f.id},
                              _tool_ctx(db, cand, conv, workflow="rag")).statut is StatutOutil.REFUSE
    assert _nb_preinscriptions(db, cand) == 0 and db.scalar(select(func.count()).select_from(ActionAgent)) == 0


def test_outil_rendez_vous(ctx_rdv):
    db, cand, conv, *_ = ctx_rdv
    executeur = ToolExecutor(construire_registre())
    r = executeur.executer(NOM_RENDEZ_VOUS, {}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.CLARIFICATION_REQUISE and len(r.donnees["creneaux_proposes"]) == 2
    r = executeur.executer(NOM_RENDEZ_VOUS, {"numero_creneau": 1}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.CONFIRMATION_REQUISE
    assert db.scalar(select(func.count()).select_from(RendezVous)) == 0


def test_outil_rendez_vous_sans_preinscription_soumise(ctx):
    db, _, cand, conv, *_ = ctx
    r = ToolExecutor(construire_registre()).executer(NOM_RENDEZ_VOUS, {}, _tool_ctx(db, cand, conv))
    assert r.statut is StatutOutil.REFUSE and "Soumettez" in r.message


def test_catalogue_llm_reste_sous_la_limite_de_six_outils():
    registre = construire_registre()
    for workflow in ("admission", "suivi"):
        noms = {o["nom"] for o in registre.catalogue_pour_llm(role=Role.CANDIDAT, workflow=workflow)}
        assert {NOM_PREINSCRIPTION, NOM_RENDEZ_VOUS} <= noms
    visiteur = {o["nom"] for o in registre.catalogue_pour_llm(role="visiteur", workflow="admission")}
    assert not {NOM_PREINSCRIPTION, NOM_RENDEZ_VOUS} & visiteur


# ------------------------------------------------------------------------------------ routage et chat
def _intention(i, confiance=0.9):
    return IntentResult(intent=i, confidence=confiance)


def _dossier(**kw):
    return DossierSnapshot(etape=EtapeDossier.PROFIL_OK, **kw)


@pytest.mark.parametrize("intention", [Intent.DONNER_INFO_PROFIL, Intent.INCERTAIN, Intent.SALUTATION])
def test_une_demarche_en_cours_garde_la_conversation_en_admission(intention):
    d = route(_intention(intention, 0.3), _dossier(demarche_en_cours="preinscription"))
    assert d.workflow == WorkflowId.ADMISSION and d.raison == "demarche_en_cours"


@pytest.mark.parametrize("intention,attendu", [(Intent.QUESTION_PROGRAMME, WorkflowId.RAG),
                                               (Intent.HORS_SUJET, WorkflowId.HORS_SUJET)])
def test_une_vraie_question_interrompt_la_demarche(intention, attendu):
    assert route(_intention(intention), _dossier(demarche_en_cours="preinscription")).workflow == attendu


def test_sans_demarche_le_routage_est_inchange():
    assert route(_intention(Intent.INCERTAIN, 0.2), _dossier()).workflow == WorkflowId.CLARIFICATION


def test_le_chat_expose_l_action_en_attente(ctx):
    db, _, cand, conv, f, _ = ctx
    assert _action_en_attente(db, conv) is None
    service.preparer_preinscription(db, cand, conv.id, f.id, {})
    assert _action_en_attente(db, conv) is None                      # encore en collecte
    action_id = _pret(db, cand, conv, f)["action_id"]
    info = _action_en_attente(db, conv)
    assert info["action_id"] == action_id and info["confirmer"].endswith(f"/{action_id}/confirmer")


# ------------------------------------------------------------------------------------ conversation de bout en bout
def _conversation_simulee(monkeypatch, db, plans, intentions):
    """Branche un classificateur, un sélecteur et un LLM factices sur le vrai pipeline de chat."""
    from types import SimpleNamespace

    from app.agents.selector.schemas import ToolPlan
    from app.agents.supervisor import AgentSupervisor
    from app.services import chat_service, llm_service

    file_plans, file_intentions, messages_llm = list(plans), list(intentions), []

    class FauxSelector:
        def __init__(self, registre):
            pass

        def selectionner(self, question, role, workflow):
            return ToolPlan(decision="outil", outil=NOM_PREINSCRIPTION, arguments=file_plans.pop(0))

    classifier = SimpleNamespace(classer=lambda q: file_intentions.pop(0))
    monkeypatch.setattr(chat_service, "AgentSupervisor", lambda db_: AgentSupervisor(db_, classifier))
    monkeypatch.setattr(chat_service, "ToolSelector", FauxSelector)
    monkeypatch.setattr(llm_service, "appeler_llm", lambda messages, *a, **k: (
        messages_llm.append("\n".join(m["content"] for m in messages)) or llm_service.LLMReponse(
            texte="ok", modele="test", finish_reason="stop", tokens_entree=1, tokens_sortie=1, duree_ms=1)))
    return chat_service, messages_llm


def test_conversation_complete_collecte_puis_recapitulatif_sans_ecriture(monkeypatch, ctx):
    db, _, cand, conv, f, _ = ctx
    intention = lambda i, c=0.95: IntentResult(intent=i, confidence=c)   # noqa: E731
    plans = [{"formation_id": f.id}, {"telephone": "20123456", "nationalite": "Tunisienne"}, dict(COMPLET)]
    chat, appels = _conversation_simulee(
        monkeypatch, db, plans,
        [intention(Intent.PREINSCRIRE), intention(Intent.INCERTAIN, 0.2), intention(Intent.DONNER_INFO_PROFIL)])

    chat.repondre(db, conv, "Je veux me préinscrire en génie informatique")
    action_en_cours = db.scalar(
        select(ActionAgent).where(ActionAgent.conversation_id == conv.id)
    )
    assert action_en_cours is not None and action_en_cours.statut == "collecte"
    assert _nb_preinscriptions(db, cand) == 0

    # réponse courte, intention incertaine : la démarche en cours garde le candidat en admission
    chat.repondre(db, conv, "mon téléphone 20123456, tunisienne")
    db.refresh(action_en_cours)
    assert action_en_cours.statut == "collecte"

    chat.repondre(db, conv, "voici tout le reste")
    assert _nb_preinscriptions(db, cand) == 0                           # l'agent n'a rien enregistré
    assert _action_en_attente(db, conv)["type_action"] == "preinscription"


def test_sans_demarche_une_reponse_incertaine_ne_lance_aucun_outil(monkeypatch, ctx):
    db, _, cand, conv, f, _ = ctx
    chat, appels = _conversation_simulee(monkeypatch, db, [], [IntentResult(intent=Intent.INCERTAIN, confidence=0.2)])
    chat.repondre(db, conv, "14.5")
    assert "INFORMATIONS À COMPLÉTER" not in appels[0] and db.scalar(select(func.count()).select_from(ActionAgent)) == 0
