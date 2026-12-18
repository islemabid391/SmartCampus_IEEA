"""Détection des besoins du router niveau 2 : mots-clés corrigés, LLM en secours."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.agents.besoins import (
    SOURCE_LLM,
    SOURCE_MOTS_CLES,
    DetecteurBesoins,
    doit_consulter_llm,
)
from app.agents.mode_router import ModeExecution, choisir_mode, detecter_besoins
from app.agents.router import RouteDecision, WorkflowId
from app.services import chat_service, llm_service
from app.services.evaluation_agent import charger_questions, evaluer_routage, metriques_routage

DONNEES = Path(__file__).resolve().parents[2] / "scripts" / "data"


def _llm(besoins) -> Mock:
    return Mock(return_value=SimpleNamespace(texte=json.dumps({"besoins": besoins})))


# ----------------------------------------------------------------------------- mots-clés

@pytest.mark.parametrize(
    ("question", "attendus"),
    [
        # « combien » + durée : une durée, pas un prix.
        ("ch7al tdoum el licence", {"details_formation"}),
        ("9adech men 3am tdoum el prepa", {"details_formation"}),
        ("chnowa el modules mta3 el licence w ch7al tdoum", {"details_formation"}),
        # « combien » seul ou avec un mot de prix : un tarif.
        ("9adech el licence", {"tarifs"}),
        ("combien d'années dure le cycle et combien il coûte ?", {"details_formation", "tarifs"}),
        # « frais d'inscription » : un seul besoin, le prix.
        ("frais d'inscription de la licence info", {"tarifs"}),
        ("conditions d'inscription et frais", {"admission", "tarifs"}),
        ("quelles sont les conditions d'inscription ?", {"admission"}),
        # Tournures tunisiennes et synonymes d'admission.
        ("kifech nod5el lel cycle ingenieur", {"admission"}),
        ("chnowa lezmni bech nod5el lel prepa", {"admission"}),
        ("b9adeha el licence info w kifech nod5el", {"admission", "tarifs"}),
        ("quels documents pour le dossier de candidature ?", {"admission"}),
    ],
)
def test_detection_par_mots_cles(question, attendus):
    assert detecter_besoins(question) == frozenset(attendus)


@pytest.mark.parametrize(
    ("question", "attendus"),
    [
        ("قداش سوم الليسانس في الإعلامية", {"tarifs"}),
        ("بقداش الماستر", {"tarifs"}),
        ("شنوة الشروط باش نقرا هندسة", {"admission"}),
        ("قدّاش تدوم الليسانس", {"details_formation"}),      # chadda ignorée ; combien + durée
        ("قداش سوم التسجيل", {"tarifs"}),                      # frais d'inscription : un seul besoin
        ("قداش سوم الليسانس وشروطها", {"admission", "tarifs"}),  # و + ال / suffixe ها retirés
        ("شنوة التكوينات الموجودة", {"catalogue"}),
        ("تنصحني بشنوة نقرا", {"orientation"}),
    ],
)
def test_detection_en_ecriture_arabe(question, attendus):
    assert detecter_besoins(question) == frozenset(attendus)


def test_le_prompt_interdit_de_deduire_un_besoin_du_nom_de_la_formation():
    from app.agents.besoins import SYSTEM_PROMPT_BESOINS

    assert "Le nom d'une formation" in SYSTEM_PROMPT_BESOINS
    assert '"Le prix de la licence" demande seulement "tarifs"' in SYSTEM_PROMPT_BESOINS


# ----------------------------------------------------------------------------- quand consulter le LLM

@pytest.mark.parametrize(
    ("question", "workflow", "attendu"),
    [
        ("le pirx de la licence", WorkflowId.RAG, True),                    # aucun besoin trouvé
        ("condtions et frais de la licence", WorkflowId.RAG, True),         # 1 besoin + « et »
        ("prix w chorout", WorkflowId.RAG, False),                          # déjà 2 besoins
        ("le prix de la licence info", WorkflowId.RAG, False),              # 1 besoin, une seule demande
        ("قداش سوم الليسانس", WorkflowId.RAG, False),                       # arabe lu par les mots-clés
        ("قداش سوم الليسانس ووقتاش", WorkflowId.RAG, True),                 # 1 besoin + « و » collé
        ("condtions et frais", WorkflowId.ADMISSION, False),                # jamais de ReAct en admission
        ("condtions et frais", WorkflowId.ORIENTATION, True),
    ],
)
def test_doit_consulter_llm(question, workflow, attendu):
    assert doit_consulter_llm(question, detecter_besoins(question), workflow) is attendu


# ----------------------------------------------------------------------------- détecteur

def test_llm_non_appele_quand_les_mots_cles_suffisent():
    appel = Mock()

    resultat = DetecteurBesoins(appel_llm=appel).detecter("le prix de la licence info", WorkflowId.RAG)

    assert resultat.besoins == frozenset({"tarifs"})
    assert resultat.source == SOURCE_MOTS_CLES
    appel.assert_not_called()


def test_llm_complete_les_besoins_manques():
    appel = _llm(["admission", "tarifs"])

    resultat = DetecteurBesoins(appel_llm=appel).detecter("condtions et frais de la licence", WorkflowId.RAG)

    assert resultat.besoins == frozenset({"admission", "tarifs"})
    assert resultat.source == SOURCE_LLM
    appel.assert_called_once()


def test_llm_ajoute_mais_ne_retire_jamais():
    """Le LLM répond seulement « admission » : le tarif trouvé par les mots-clés est gardé."""
    resultat = DetecteurBesoins(appel_llm=_llm(["admission"])).detecter(
        "condtions et frais de la licence", WorkflowId.RAG
    )

    assert resultat.besoins == frozenset({"admission", "tarifs"})


def test_valeurs_inventees_par_le_llm_ignorees():
    resultat = DetecteurBesoins(appel_llm=_llm(["tarifs", "bourse", 42])).detecter(
        "le pirx de la licence", WorkflowId.RAG
    )

    assert resultat.besoins == frozenset({"tarifs"})


@pytest.mark.parametrize(
    "reponse",
    [
        SimpleNamespace(texte="je ne sais pas"),
        SimpleNamespace(texte='{"autre": 1}'),
        SimpleNamespace(texte=None),
    ],
)
def test_reponse_llm_invalide_garde_les_mots_cles(reponse):
    resultat = DetecteurBesoins(appel_llm=Mock(return_value=reponse)).detecter(
        "condtions et frais", WorkflowId.RAG
    )

    assert resultat.besoins == frozenset({"tarifs"})
    assert resultat.source == SOURCE_MOTS_CLES


def test_llm_indisponible_garde_les_mots_cles():
    appel = Mock(side_effect=llm_service.LLMIndisponible())

    resultat = DetecteurBesoins(appel_llm=appel).detecter("condtions et frais", WorkflowId.RAG)

    assert resultat.besoins == frozenset({"tarifs"})


def test_le_llm_recoit_le_message_original():
    appel = _llm([])

    DetecteurBesoins(appel_llm=appel).detecter("le pirx de la licence", WorkflowId.RAG)

    assert "le pirx de la licence" in appel.call_args.args[0][1]["content"]


# ----------------------------------------------------------------------------- choix du mode

def test_choisir_mode_utilise_les_besoins_fournis():
    decision = RouteDecision(WorkflowId.RAG, "test")

    mode = choisir_mode(decision, "condtions et frais", besoins=frozenset({"admission", "tarifs"}))

    assert mode.mode is ModeExecution.REACT


def test_besoins_fournis_n_autorisent_pas_react_en_admission():
    decision = RouteDecision(WorkflowId.ADMISSION, "test")

    mode = choisir_mode(decision, "x", besoins=frozenset({"admission", "tarifs"}))

    assert mode.mode is ModeExecution.DIRECT


# ----------------------------------------------------------------------------- jeux d'évaluation

def test_jeu_difficile_valide():
    questions = charger_questions(DONNEES / "questions_agent_difficiles.json")

    assert len(questions) == 25
    assert len({q["id"] for q in questions}) == 25


def test_ancien_jeu_reste_parfait_avec_le_detecteur():
    """Non-régression : avec un LLM qui ne trouve rien, l'ancien jeu reste à 100 %."""
    resultats = evaluer_routage(charger_questions(DONNEES / "questions_agent.json"), DetecteurBesoins(_llm([])))

    metriques = metriques_routage(resultats)
    assert metriques["exactitude_mode"] == 1.0
    assert metriques["exactitude_besoins"] == 1.0


def test_mots_cles_seuls_sur_le_jeu_difficile():
    """Mots-clés seuls : au moins 96 % de bons modes et 84 % de bons besoins (84 % et 44 % au départ)."""
    resultats = evaluer_routage(charger_questions(DONNEES / "questions_agent_difficiles.json"))

    metriques = metriques_routage(resultats)
    assert metriques["exactitude_mode"] >= 0.96
    assert metriques["exactitude_besoins"] >= 0.84


# ----------------------------------------------------------------------------- intégration au chat

def _executer(monkeypatch, besoins_detectes, actif=True):
    appels = {}

    class FauxDetecteur:
        def detecter(self, question, workflow):
            appels["detecteur"] = (question, workflow)
            from app.agents.besoins import ResultatBesoins
            return ResultatBesoins(frozenset(besoins_detectes), SOURCE_LLM)

    def fausse_boucle(**kwargs):
        appels["decision"] = kwargs["decision"]
        return None

    monkeypatch.setattr(chat_service, "DetecteurBesoins", FauxDetecteur)
    monkeypatch.setattr(chat_service, "_executer_boucle", fausse_boucle)
    monkeypatch.setattr(chat_service.settings, "agent_besoins_llm_actif", actif)
    monkeypatch.setattr(chat_service.settings, "agent_react_actif", True)

    supervision = SimpleNamespace(decision=RouteDecision(WorkflowId.RAG, "test"))
    _, _, mode = chat_service.executer_agent(
        question="condtions et frais", db=None, conversation=None, session=None, supervision=supervision,
    )
    return mode, appels


def test_chat_utilise_les_besoins_du_detecteur(monkeypatch):
    mode, appels = _executer(monkeypatch, {"admission", "tarifs"})

    assert appels["detecteur"] == ("condtions et frais", WorkflowId.RAG)
    assert mode == "react"
    assert appels["decision"].besoins == frozenset({"admission", "tarifs"})


def test_chat_sans_detecteur_quand_desactive(monkeypatch):
    mode, appels = _executer(monkeypatch, {"admission", "tarifs"}, actif=False)

    assert "detecteur" not in appels
    assert mode == "direct"   # mots-clés seuls : « condtions » n'est pas reconnu


def test_detecteur_par_defaut_en_mode_json(monkeypatch):
    recu = {}

    def faux(messages, **kwargs):
        recu.update(kwargs)
        return SimpleNamespace(texte=json.dumps({"besoins": ["tarifs"]}))

    monkeypatch.setattr(llm_service, "appeler_llm", faux)

    DetecteurBesoins().detecter("le pirx de la licence", WorkflowId.RAG)

    assert recu == {"format_json": True}
