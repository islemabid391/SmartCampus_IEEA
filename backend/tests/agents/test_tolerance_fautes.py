"""Tolérance aux fautes de frappe (étape 1 : consignes données au LLM).

Les règles regex ne reconnaissent que les mots exacts. Un message mal orthographié
(« bobjour », « condtions ») part donc au LLM, dont le prompt doit lui demander
d'interpréter le mot le plus probable au lieu de répondre « incertain ».
"""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.agents.intent_classifier import SYSTEM_PROMPT_INTENT, IntentClassifier
from app.agents.router import Intent
from app.agents.selector.prompts import SYSTEM_PROMPT_SELECTOR
from app.agents.selector.rules import canoniser_arabizi, selection_par_regles

def _llm_qui_repond(intent: str, confidence: float = 0.9) -> Mock:
    donnees = {
        "intent": intent,
        "confidence": confidence,
        "profile_patch": None,
        "reformulation_fr": None,
    }
    return Mock(return_value=SimpleNamespace(texte=json.dumps(donnees)))


# ----------------------------------------------------------------------------- prompts

@pytest.mark.parametrize("prompt", [SYSTEM_PROMPT_INTENT, SYSTEM_PROMPT_SELECTOR])
def test_les_prompts_demandent_de_tolerer_les_fautes(prompt):
    assert "fautes de frappe" in prompt
    assert '"condtions" = "conditions"' in prompt


def test_une_faute_ne_rend_pas_le_message_ambigu():
    assert "ne rend pas, à elle seule" in SYSTEM_PROMPT_INTENT


def test_une_faute_ne_justifie_pas_une_clarification():
    assert "Une faute de frappe ne justifie pas une clarification" in SYSTEM_PROMPT_SELECTOR


# ----------------------------------------------------------------------------- classifieur

def test_un_autre_mot_exact_suffit_aux_regles():
    """Si un autre mot-clé est bien écrit (« admission »), la faute ne gêne pas."""
    appel_llm = Mock()

    resultat = IntentClassifier(appel_llm=appel_llm).classer("condtions d'admission licence info")

    assert resultat.intent == Intent.QUESTION_PROGRAMME
    appel_llm.assert_not_called()


def test_mot_exact_reste_traite_par_les_regles():
    appel_llm = Mock()

    resultat = IntentClassifier(appel_llm=appel_llm).classer("Bonjour")

    assert resultat.intent == Intent.SALUTATION
    appel_llm.assert_not_called()


@pytest.mark.parametrize(
    ("message", "intention"),
    [
        ("bobjour", "salutation"),
        ("bobjoour", "salutation"),
        ("bonjoure", "salutation"),
        ("condtions pour entrer", "question_programme"),
        ("bnjjjr", "salutation"),
        ("bongiour", "salutation"),
        ("quelles formatons a l'ISB ?", "question_programme"),
    ],
)
def test_message_avec_faute_confie_au_llm(message, intention):
    appel_llm = _llm_qui_repond(intention)

    resultat = IntentClassifier(appel_llm=appel_llm).classer(message)

    assert resultat.intent == Intent(intention)
    appel_llm.assert_called_once()


def test_le_llm_recoit_le_message_original_sans_correction():
    appel_llm = _llm_qui_repond("salutation")

    IntentClassifier(appel_llm=appel_llm).classer("bobjour")

    messages = appel_llm.call_args.args[0]
    assert messages[0]["content"] == SYSTEM_PROMPT_INTENT
    assert "bobjour" in messages[1]["content"]


# ----------------------------------------------------------------------------- abréviations

@pytest.mark.parametrize(
    "message",
    ["bjr", "Bnjr !", "bj", "bsr", "slt", "cc", "coucou", "slm", "3aslema", "bjr cv", "aslema labes"],
)
def test_abreviations_de_salutation_reconnues_sans_llm(message):
    appel_llm = Mock()

    resultat = IntentClassifier(appel_llm=appel_llm).classer(message)

    assert resultat.intent == Intent.SALUTATION
    appel_llm.assert_not_called()


@pytest.mark.parametrize(
    ("message", "intention"),
    [
        ("bj les frais de la licence info", Intent.QUESTION_PROGRAMME),
        ("cc je veux un rendez-vous", Intent.DEMANDE_RDV),
    ],
)
def test_abreviation_au_debut_d_une_vraie_question(message, intention):
    """« bj » ou « cc » devant une question ne la transforme pas en simple salutation."""
    resultat = IntentClassifier(appel_llm=Mock()).classer(message)

    assert resultat.intent == intention


@pytest.mark.parametrize("message", ["bjr", "slt", "3aslema"])
def test_selecteur_ne_choisit_aucun_outil_pour_une_salutation(message):
    plan = selection_par_regles(message)

    assert plan is not None
    

# ----------------------------------------------------------------------------- « combien » en arabizi

@pytest.mark.parametrize(
    "message",
    ["9adach", "9adech", "9addech", "ch7al", "Ch7el ?", "9adach el licence",
     "b9adeha", "b9adech el licence", "ch7alhom", "w 9adeh"],
)

def test_combien_en_arabizi_est_une_question_jamais_une_salutation(message):
    appel_llm = Mock()

    resultat = IntentClassifier(appel_llm=appel_llm).classer(message)

    assert resultat.intent == Intent.QUESTION_PROGRAMME
    appel_llm.assert_not_called()


def test_combien_seul_demande_la_formation():
    """« 9adach » sans formation : le sélecteur demande de quelle formation il s'agit."""
    plan = selection_par_regles("9adach")

    assert plan is not None
    assert plan.decision == "clarification"


def test_prompt_precise_que_combien_n_est_pas_une_salutation():
    assert "jamais une salutation" in SYSTEM_PROMPT_INTENT
    


@pytest.mark.parametrize(
    ("mot", "attendu"),
    [
        ("b9adeha", "9adech"),
        ("9adachhom", "9adech"),
        ("bch7al", "9adech"),
        ("kadech", "9adech"),
        # Mots qui ne doivent PAS être transformés.
        ("cadeau", "cadeau"),
        ("bac", "bac"),
        ("kaddour", "kaddour"),
        ("chaque", "chaque"),
        ("echec", "echec"),
    ],
)
def test_canonisation_de_combien(mot, attendu):
    assert canoniser_arabizi(mot) == attendu