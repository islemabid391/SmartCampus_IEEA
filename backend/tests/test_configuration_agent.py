"""Tests SA-67 : outils métier et sources autorisés pour l'agent, et leur API."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from app.agents.decision import decider_execution
from app.agents.router import WorkflowId
from app.agents.tools.builtin import construire_registre
from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation, Tarif
from app.models.configuration_agent import ConfigurationAgent
from app.models.journal_action import JournalAction
from app.models.utilisateur import Utilisateur
from app.services import chat_service
from app.services import configuration_agent_service as service
from app.services.recherche_service import rechercher_passages

# Les helpers de SA-46 créent et indexent de vrais documents (faux embeddings).
from tests.test_recherche import _doc, faux_embeddings, file_de_taches_vide, iit, sans_vrai_modele  # noqa: F401
from app.services.indexation_service import traiter_taches

URL = "/api/v1/agent/configuration"
TOUS_LES_OUTILS = sorted(service.outils_predefinis())


@pytest.fixture(autouse=True)
def configuration_vierge(db_session):
    """Chaque test part de la configuration par défaut, même si un responsable a modifié
    la configuration de la base de développement (Swagger). Annulé à la fin du test."""
    db_session.execute(delete(ConfigurationAgent))
    db_session.flush()


@pytest.fixture
def responsable(iit):
    """Un responsable (de l'IIT) : rôle requis pour configurer l'agent."""
    return iit


@pytest.fixture
def entete(responsable):
    return {"Authorization": f"Bearer {create_access_token(responsable.id, responsable.role)}"}


# ----------------------------------------------------------------------------- service

def test_par_defaut_tout_est_autorise(db_session):
    configuration = service.lire_configuration(db_session)
    assert configuration.outils == set(TOUS_LES_OUTILS) and configuration.sources == set(service.SOURCES)
    assert not configuration.personnalisee
    assert configuration.types_documents == ["autre", "brochure", "faq", "reglement", "tarifs"]


def test_chaque_outil_predefini_a_une_source_declaree():
    assert set(service.SOURCE_DES_OUTILS) == set(TOUS_LES_OUTILS)
    assert set(filter(None, service.SOURCE_DES_OUTILS.values())) <= set(service.SOURCES)


def test_modifier_et_journaliser(db_session, responsable):
    configuration = service.modifier_configuration(
        db_session, responsable, ["lister_formations", "lire_etat_dossier"], ["catalogue_officiel", "documents_faq"])
    assert configuration.outils == {"lister_formations", "lire_etat_dossier"}
    assert configuration.types_documents == ["faq"] and configuration.personnalisee
    assert configuration.maj_par_id == responsable.id
    journal = db_session.scalar(                       # la plus récente : la base de dev peut
        select(JournalAction)                         # déjà contenir des modifications Swagger
        .where(JournalAction.evenement == "configuration_agent")
        .order_by(JournalAction.id.desc())
    )
    assert journal.utilisateur_id == responsable.id
    assert "consulter_tarifs" in journal.details["outils_desactives"]
    assert "documents_brochure" in journal.details["sources_desactivees"]


def test_noms_inconnus_refuses_sans_rien_enregistrer(db_session, responsable):
    with pytest.raises(service.ConfigurationInvalide, match="supprimer_formation"):
        service.modifier_configuration(db_session, responsable, ["supprimer_formation"], [])
    with pytest.raises(service.ConfigurationInvalide, match="internet"):
        service.modifier_configuration(db_session, responsable, [], ["internet"])
    assert not service.lire_configuration(db_session).personnalisee


def test_source_desactivee_desactive_ses_outils(db_session, responsable):
    configuration = service.modifier_configuration(db_session, responsable, TOUS_LES_OUTILS, ["documents_faq"])
    sans_catalogue = {"lire_etat_dossier", "preparer_preinscription", "preparer_rendez_vous"}   # SA-76
    assert configuration.outils_effectifs == sans_catalogue
    assert not configuration.catalogue_autorise
    assert construire_registre(configuration.outils_effectifs).noms() == sorted(sans_catalogue)


# ----------------------------------------------------------------------------- application au chat

def test_l_agent_ne_voit_que_les_outils_autorises(db_session, responsable, monkeypatch):
    service.modifier_configuration(db_session, responsable, ["lister_formations"], list(service.SOURCES))
    vus = {}

    class Selecteur:
        def __init__(self, registre):
            vus["outils"] = registre.noms()

        def selectionner(self, question, role, workflow):
            from app.agents.selector.schemas import ToolPlan
            return ToolPlan(decision="outil", outil="consulter_tarifs", arguments={"formation_id": 1})

    monkeypatch.setattr(chat_service, "ToolSelector", Selecteur)
    supervision = SimpleNamespace(decision=SimpleNamespace(workflow=WorkflowId.RAG))
    trace = chat_service._executer_boucle(
        question="Combien coûte la licence ?", db=db_session,
        conversation=SimpleNamespace(id=1, utilisateur_id=None), session=SimpleNamespace(id=2),
        supervision=supervision,
        decision=decider_execution(supervision.decision, "Combien coûte la licence ?"))
    assert vus["outils"] == ["lister_formations"]
    # même si le sélecteur demande un outil désactivé, il n'est pas exécuté
    assert trace.etapes[0].resultat.statut.value == "refuse"


def test_sources_appliquees_au_contexte_rag(db_session, monkeypatch):
    appels = {}
    monkeypatch.setattr(chat_service, "construire_contexte_officiel", lambda db, q, **kw: "CATALOGUE")
    monkeypatch.setattr(chat_service, "rechercher_passages",
                        lambda db, q, **kw: appels.update(kw) or [])
    seulement_faq = service.Configuration(frozenset(), frozenset({"documents_faq"}))
    contexte, _ = chat_service.rechercher_contexte_rag(db_session, "frais ?", configuration=seulement_faq)
    assert "CATALOGUE" not in contexte                                   # catalogue désactivé
    assert appels["types_documents"] == ["faq"]


def test_outil_tarifs_desactive_retire_les_tarifs_du_catalogue(db_session):
    etab = Etablissement(code="TCFG", nom="Établissement test SA-67")
    db_session.add(etab)
    db_session.flush()
    formation = Formation(etablissement_id=etab.id, code="TCFG-LIC", nom="Licence test SA67",
                          cycle="licence", duree_annees=3, statut_publication="publie")
    db_session.add(formation)
    db_session.flush()
    db_session.add(Tarif(formation_id=formation.id, frais_scolarite=Decimal("98765"), devise="TND",
                         statut_publication="publie"))
    db_session.flush()
    question = "Licence test SA67 combien ?"

    tout = service.configuration_par_defaut()
    contexte, _ = chat_service.rechercher_contexte_rag(db_session, question, configuration=tout)
    assert "98765" in contexte

    sans_tarifs = service.Configuration(tout.outils - {"consulter_tarifs"}, tout.sources)
    contexte, _ = chat_service.rechercher_contexte_rag(db_session, question, configuration=sans_tarifs)
    assert "Licence test SA67" in contexte          # la formation reste présentée
    assert "98765" not in contexte                   # mais plus son tarif
    assert "pas autorisé à communiquer les tarifs" in contexte


def test_recherche_limitee_aux_types_autorises(db_session, iit):
    _doc(db_session, iit, "Les frais de la licence sont de 5800 TND.", "Brochure", "brochure")
    _doc(db_session, iit, "FAQ : les frais de la licence se paient en trois tranches.", "FAQ", "faq")
    traiter_taches(db_session)
    textes = " ".join(p.texte for p in rechercher_passages(db_session, "frais de la licence",
                                                           types_documents=["faq"]))
    assert "trois tranches" in textes and "5800" not in textes
    assert rechercher_passages(db_session, "frais de la licence", types_documents=[]) == []


# ----------------------------------------------------------------------------- API

def test_api_reservee_aux_responsables(client, db_session):
    assert client.get(URL).status_code == 401
    candidat = Utilisateur(email="sa67.candidat@example.com", mot_de_passe_hash="x", role="candidat",
                           nom="Test", prenom="SA67")
    db_session.add(candidat)
    db_session.flush()
    entete = {"Authorization": f"Bearer {create_access_token(candidat.id, candidat.role)}"}
    assert client.get(URL, headers=entete).status_code == 403
    assert client.put(URL, headers=entete, json={"outils_autorises": [], "sources_autorisees": []}).status_code == 403


def test_api_lire_modifier_reinitialiser(client, entete, responsable):
    corps = client.get(URL, headers=entete).json()
    assert {o["nom"] for o in corps["outils"]} == set(TOUS_LES_OUTILS)
    assert all(o["autorise"] and o["actif"] for o in corps["outils"]) and not corps["personnalisee"]

    r = client.put(URL, headers=entete, json={"outils_autorises": ["consulter_tarifs"],
                                              "sources_autorisees": ["documents_faq"]})
    assert r.status_code == 200, r.text
    outils = {o["nom"]: o for o in r.json()["outils"]}
    assert outils["consulter_tarifs"]["autorise"] and not outils["consulter_tarifs"]["actif"]   # source coupée
    assert not outils["lister_formations"]["autorise"]
    assert r.json()["maj_par_id"] == responsable.id and r.json()["personnalisee"]

    r = client.put(URL, headers=entete, json={"outils_autorises": ["inventer_un_tarif"], "sources_autorisees": []})
    assert r.status_code == 422 and "inventer_un_tarif" in r.json()["detail"]

    r = client.post(f"{URL}/reinitialiser", headers=entete)
    assert all(o["actif"] for o in r.json()["outils"]) and all(s["autorisee"] for s in r.json()["sources"])