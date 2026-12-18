"""Tests SA-66 : profil à demander, comparaison aux prérequis et recommandations expliquées.

Chaque test crée un établissement « TST » et un domaine propre (« astronomie ») dans la
transaction du test : les formations réelles de la base ne gênent pas les résultats.
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents.selector.rules import selection_par_regles
from app.agents.selector.selector import ToolSelector
from app.agents.supervisor import AgentSupervisor
from app.agents.tools.base import StatutOutil, ToolContext
from app.agents.tools.builtin import construire_registre
from app.agents.tools.executor import ToolExecutor
from app.models.catalogue import ConditionAdmission, Etablissement, Formation
from app.models.utilisateur import Conversation, ProfilAcademique, Utilisateur
from app.services import chat_service, orientation_service
from app.services.llm_service import LLMReponse
from app.services.memoire_service import creer_conversation, mettre_a_jour_memoire
from app.services.session_service import creer_session

PROFIL_COMPLET = {
    "niveau_scolaire": "Terminale",
    "section_bac": "Mathématiques",
    "centres_interet": ["Astronomie"],
    "objectif_professionnel": "Licence",
    "moyenne": 14.0,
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


def _codes(evaluations):
    return [ev.formation.code for ev in evaluations]


# ----------------------------------------------------------------------------- profil à demander

def test_informations_a_demander_dans_l_ordre():
    assert orientation_service.champs_manquants({}) == [
        "niveau_scolaire", "section_bac", "centres_interet", "objectif_professionnel"]
    profil = {"niveau_scolaire": "Terminale", "section_bac": "Maths"}
    assert orientation_service.prochaine_question(profil) == orientation_service.QUESTIONS["centres_interet"]
    assert orientation_service.prochaine_question(PROFIL_COMPLET) is None
    assert orientation_service.champs_manquants({**PROFIL_COMPLET, "centres_interet": []}) == ["centres_interet"]


@pytest.mark.parametrize("texte, annees", [
    ("Terminale", 0), ("Bac obtenu", 0), ("Bac+2", 2), ("bac + 3", 3),
    ("Prépa (bac+1 à bac+2)", 1), ("Bac+3 (licence)", 3), ("licence", 3), ("mastère", 5), ("", None),
])
def test_niveau_en_annees(texte, annees):
    assert orientation_service.niveau_en_annees(texte) == annees


@pytest.mark.parametrize("message, attendu", [
    ("je suis en terminale bac math", {"niveau_scolaire": "Terminale", "section_bac": "Mathématiques"}),
    ("j'ai eu mon bac l'année dernière", {"niveau_scolaire": "Bac obtenu"}),
    ("je suis bac+2", {"niveau_scolaire": "Bac+2"}),
    ("je suis en prépa", {"niveau_scolaire": "Prépa (bac+1 à bac+2)"}),
])
def test_extraction_du_niveau(message, attendu):
    infos = chat_service.extraire_infos_memoire(message)
    for champ, valeur in attendu.items():
        assert infos[champ] == valeur


# ----------------------------------------------------------------------------- recommandations

def test_profil_incomplet_donne_une_question(db_session, catalogue):
    r = orientation_service.recommander(db_session, {"niveau_scolaire": "Terminale"})
    assert not r.complet and r.recommandations == []
    assert r.question == orientation_service.QUESTIONS["section_bac"]


def test_recommandations_expliquees_et_prerequis(db_session, catalogue):
    r = orientation_service.recommander(db_session, PROFIL_COMPLET)
    assert _codes(r.recommandations) == ["TST-LIC-ASTRO", "TST-PREPA"]            # meilleur score d'abord
    licence = r.recommandations[0]
    assert licence.score == 100 and orientation_service.compatibilite(licence.score) == "forte"
    assert any("au cœur de la formation" in raison for raison in licence.raisons)
    assert any("moyenne (14) atteint le minimum de 12" in raison for raison in licence.raisons)
    assert "Étude du dossier" in licence.prerequis
    # bachelier : le cycle ingénieur demande bac+2 → écarté avec sa raison
    assert _codes(r.ecartees) == ["TST-ING-ASTRO"] and "bac+2" in r.ecartees[0].exclusion
    assert "TST-CACHEE" not in _codes(r.recommandations + r.ecartees)              # brouillon


def test_prerequis_non_satisfaits_ecartent_la_formation(db_session, catalogue):
    r = orientation_service.recommander(db_session, {**PROFIL_COMPLET, "moyenne": 10.5})
    assert "TST-LIC-ASTRO" not in _codes(r.recommandations)
    assert any("moyenne minimale de 12" in ev.exclusion for ev in r.ecartees)
    r = orientation_service.recommander(db_session, {**PROFIL_COMPLET, "section_bac": "Lettres"})
    assert any("section du bac non acceptée" in ev.exclusion for ev in r.ecartees)


def test_moyenne_inconnue_a_verifier(db_session, catalogue):
    profil = {k: v for k, v in PROFIL_COMPLET.items() if k != "moyenne"}
    r = orientation_service.recommander(db_session, profil)
    licence = next(ev for ev in r.recommandations if ev.formation.code == "TST-LIC-ASTRO")
    assert any("moyenne minimale de 12" in point for point in licence.a_verifier)
    assert licence.score == 100 - orientation_service.PENALITE_A_VERIFIER


def test_licencie_vise_le_cycle_ingenieur(db_session, catalogue):
    profil = {**PROFIL_COMPLET, "niveau_scolaire": "Bac+3 (licence)",
              "objectif_professionnel": "Cycle ingénieur"}
    r = orientation_service.recommander(db_session, profil)
    assert _codes(r.recommandations)[0] == "TST-ING-ASTRO"
    assert "Concours d'accès" in r.recommandations[0].prerequis
    assert {"TST-LIC-ASTRO", "TST-PREPA"} <= set(_codes(r.ecartees))               # niveau inférieur


def test_domaine_sans_formation(db_session, catalogue):
    r = orientation_service.recommander(db_session, {**PROFIL_COMPLET, "centres_interet": ["Médecine vétérinaire"]})
    assert r.complet and r.recommandations == [] and r.ecartees == []


# ----------------------------------------------------------------------------- outil de l'agent

@pytest.fixture
def conversation(db_session):
    session, _token = creer_session(db_session)
    return session, creer_conversation(db_session, session)


def _executer(db, session, conversation, workflow="orientation", utilisateur_id=None):
    ctx = ToolContext(db=db, role="visiteur" if utilisateur_id is None else "candidat",
                      utilisateur_id=utilisateur_id, candidat_id=None,
                      session_id=session.id if session else None, conversation_id=conversation.id,
                      workflow=workflow, trace_id="test-sa66")
    return ToolExecutor(construire_registre()).executer("recommander_formations", {}, ctx)


def test_outil_profil_incomplet_pose_la_question(db_session, catalogue, conversation):
    session, conv = conversation
    mettre_a_jour_memoire(db_session, conv, {"niveau_scolaire": "Terminale"})
    res = _executer(db_session, session, conv, workflow="profil")             # aussi en workflow profil
    assert res.statut is StatutOutil.CLARIFICATION_REQUISE
    assert res.donnees["question_a_poser"] == orientation_service.QUESTIONS["section_bac"]
    assert "diplôme (section du baccalauréat)" in res.donnees["informations_manquantes"]


def test_outil_recommande_avec_raisons(db_session, catalogue, conversation):
    session, conv = conversation
    mettre_a_jour_memoire(db_session, conv, PROFIL_COMPLET)
    res = _executer(db_session, session, conv)
    assert res.statut is StatutOutil.OK
    premiere = res.donnees["recommandations"][0]
    assert premiere["code"] == "TST-LIC-ASTRO" and premiere["compatibilite"] == "forte"
    assert premiere["raisons"] and premiere["prerequis"]
    assert res.donnees["formations_ecartees"][0]["nom"] == "Cycle ingénieur en Astronomie"
    assert res.donnees["regles"] == orientation_service.VERSION_REGLES
    assert "pas une décision d'admission" in res.donnees["avertissement"]
    assert "tarif" not in str(res.donnees).lower()


def _candidat_avec_profil_enregistre(db_session):
    """Compte dont le profil enregistré est complet (celui de « l'étudiant 2 »)."""
    candidat = Utilisateur(email="sa66@example.com", mot_de_passe_hash="x", role="candidat",
                           nom="Test", prenom="SA66")
    db_session.add(candidat)
    db_session.flush()
    db_session.add(ProfilAcademique(utilisateur_id=candidat.id, niveau_scolaire="Terminale",
                                    section_bac="Mathématiques", moyenne=Decimal("14"),
                                    centres_interet=["Astronomie"], objectif_professionnel="Licence"))
    db_session.flush()
    return candidat


def test_profil_enregistre_du_compte_jamais_charge(db_session, catalogue):
    """Une personne qui discute depuis le compte d'un autre étudiant n'hérite pas de son profil."""
    candidat = _candidat_avec_profil_enregistre(db_session)
    conv = Conversation(utilisateur_id=candidat.id, memoire={})
    db_session.add(conv)
    db_session.flush()
    res = _executer(db_session, None, conv, utilisateur_id=candidat.id)
    assert res.statut is StatutOutil.CLARIFICATION_REQUISE                      # profil redemandé
    assert res.donnees["question_a_poser"] == orientation_service.QUESTIONS["niveau_scolaire"]
    assert "Astronomie" not in str(res.donnees) and "14" not in str(res.donnees)

    # seul ce qui est dit dans la conversation compte
    conv.memoire = {**PROFIL_COMPLET, "centres_interet": ["Astronomie"]}
    db_session.flush()
    res = _executer(db_session, None, conv, utilisateur_id=candidat.id)
    assert res.statut is StatutOutil.OK and res.donnees["profil_utilise"]["moyenne"] == 14.0


def test_superviseur_ignore_le_profil_enregistre(db_session):
    from app.agents.router import Intent
    candidat = _candidat_avec_profil_enregistre(db_session)
    superviseur = AgentSupervisor(db_session, _classifier(Intent.DEMANDE_ORIENTATION))
    resultat = superviseur.traiter("conseille-moi", utilisateur_id=candidat.id, memoire={})
    assert resultat.decision.workflow.value == "profil"                         # profil à redemander
    assert resultat.dossier.champs_profil_manquants == orientation_service.CHAMPS_OBLIGATOIRES

def test_outil_refuse_la_conversation_d_un_autre(db_session, catalogue, conversation):
    _session, conv = conversation
    autre, _ = creer_session(db_session)
    res = _executer(db_session, autre, conv)
    assert res.statut is StatutOutil.REFUSE


# ----------------------------------------------------------------------------- sélection et routage

@pytest.mark.parametrize("question", [
    "Quelle formation me conseilles-tu ?", "aide moi à choisir", "tensa7ni b chnowa nakra",
    "je ne sais pas quoi choisir",
])
def test_regle_orientation(question):
    plan = selection_par_regles(question)
    assert plan.decision == "outil" and plan.outil == "recommander_formations"


def test_regle_hors_workflow_laisse_le_llm_choisir(monkeypatch):
    appels = []

    def faux_llm(messages, **kwargs):
        appels.append(messages)
        return LLMReponse(texte='{"decision": "aucun", "raison": "test"}', modele="m",
                          finish_reason="stop", tokens_entree=1, tokens_sortie=1, duree_ms=1)
    monkeypatch.setattr("app.agents.selector.selector.llm_service.appeler_llm", faux_llm)
    plan = ToolSelector(construire_registre()).selectionner(
        "Quelle formation me conseilles-tu ?", role="visiteur", workflow="rag")
    assert plan.decision == "aucun" and len(appels) == 1


def _classifier(intent, **profil):
    from app.agents.router import IntentResult, ProfilePatch
    patch = ProfilePatch(**profil) if profil else None
    return SimpleNamespace(classer=lambda question: IntentResult(intent=intent, confidence=0.99,
                                                                 profile_patch=patch))


def test_superviseur_utilise_le_profil_de_la_conversation(db_session):
    from app.agents.router import Intent
    superviseur = AgentSupervisor(db_session, _classifier(Intent.DEMANDE_ORIENTATION))
    incomplet = superviseur.traiter("conseille-moi", memoire={"niveau_scolaire": "Terminale"})
    assert incomplet.decision.workflow.value == "profil"
    assert incomplet.dossier.champs_profil_manquants[0] == "section_bac"
    complet = superviseur.traiter("conseille-moi", memoire=PROFIL_COMPLET)
    assert complet.decision.workflow.value == "orientation"


def test_profil_du_message_compte_tout_de_suite(db_session):
    from app.agents.router import Intent
    # le dernier champ manquant (objectif) est donné dans le message lui-même
    memoire = {k: v for k, v in PROFIL_COMPLET.items() if k != "objectif_professionnel"}
    superviseur = AgentSupervisor(db_session, _classifier(Intent.DEMANDE_ORIENTATION,
                                                          objectif_professionnel="Licence"))
    assert superviseur.traiter("je vise une licence, conseille-moi", memoire=memoire
                               ).decision.workflow.value == "orientation"


def test_consigne_profil_pose_la_prochaine_question(db_session):
    from app.agents.router import Intent
    superviseur = AgentSupervisor(db_session, _classifier(Intent.DONNER_INFO_PROFIL,
                                                          niveau_scolaire="Terminale"))
    supervision = superviseur.traiter("je suis en terminale", memoire={})
    consigne = chat_service.construire_consigne_agentique(supervision)
    assert supervision.decision.workflow.value == "profil"
    assert orientation_service.QUESTIONS["section_bac"] in consigne      # niveau connu → section


def test_chat_retient_le_profil_extrait_avant_les_outils(monkeypatch):
    """Le profil extrait par le classificateur est enregistré avant l'appel des outils."""
    from app.agents.router import (DossierSnapshot, EtapeDossier, Intent, IntentResult,
                                   ProfilePatch, RouteDecision, WorkflowId)
    from app.agents.supervisor import SupervisionResult

    evenements = []
    supervision = SupervisionResult(
        intent=IntentResult(intent=Intent.DONNER_INFO_PROFIL, confidence=0.99,
                            profile_patch=ProfilePatch(section_bac="Mathématiques")),
        dossier=DossierSnapshot(etape=EtapeDossier.PROFIL_INCOMPLET, champs_profil_manquants=["centres_interet"]),
        decision=RouteDecision(workflow=WorkflowId.PROFIL, raison="info_profil"),
    )

    class FauxSupervisor:
        def __init__(self, db):
            pass

        def traiter(self, question, utilisateur_id=None, memoire=None):
            return supervision

    monkeypatch.setattr(chat_service, "AgentSupervisor", FauxSupervisor)
    monkeypatch.setattr(chat_service, "get_historique", lambda db, conversation: [])
    monkeypatch.setattr(chat_service, "get_memoire", lambda conversation: {})
    monkeypatch.setattr(chat_service, "mettre_a_jour_memoire",
                        lambda db, conv, infos: evenements.append(("memoire", infos)))
    monkeypatch.setattr(chat_service, "_executer_boucle",
                        lambda **kw: evenements.append(("outils", None)))
    monkeypatch.setattr(chat_service, "ajouter_message",
                        lambda db, session, conversation, role, contenu, **kw: SimpleNamespace(role=role, contenu=contenu))
    monkeypatch.setattr(chat_service.llm_service, "appeler_llm",
                        lambda messages: evenements.append(("llm", messages[0]["content"])) or LLMReponse(
                            texte="ok", modele="m", finish_reason="stop", tokens_entree=1,
                            tokens_sortie=1, duree_ms=1))
    chat_service.repondre(db=object(), conversation=SimpleNamespace(id=1, utilisateur_id=None),
                          question="mon bac c'est maths", session=None)
    ordre = [e[0] for e in evenements]
    assert ("memoire", {"section_bac": "Mathématiques"}) in evenements
    assert ordre.index("memoire") < ordre.index("outils") < ordre.index("llm")
    systeme = next(e[1] for e in evenements if e[0] == "llm")
    assert orientation_service.QUESTIONS["centres_interet"] in systeme    # la prochaine question