
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.agents.intent_classifier import IntentClassifier
from app.agents.router import Intent
from app.services import llm_service


@pytest.mark.parametrize(
    ("question", "intention"),
    [
        ("Bonjour", Intent.SALUTATION),
        ("Je veux passer le QCM", Intent.PASSER_QCM),
        (
            "Je voudrais prendre un rendez-vous",
            Intent.DEMANDE_RDV,
        ),
        ("Je veux me préinscrire", Intent.PREINSCRIRE),
        (
            "Compare génie logiciel et data science",
            Intent.COMPARER,
        ),
        (
            "Je cherche une orientation pour mes études",
            Intent.DEMANDE_ORIENTATION,
        ),
        (
            "Quel est le programme de génie logiciel ?",
            Intent.QUESTION_PROGRAMME,
        ),
                # Vie académique (règlement, absences, examens) : information officielle, pas hors sujet.
        (
            "Quel est le règlement des absences à l'IIT ?",
            Intent.QUESTION_PROGRAMME,
        ),
        (
            "Quand sont les examens de rattrapage ?",
            Intent.QUESTION_PROGRAMME,
        ),
    ],
)
def test_intentions_deterministes(question, intention):
    appel_llm = Mock()
    classifier = IntentClassifier(appel_llm=appel_llm)

    resultat = classifier.classer(question)

    assert resultat.intent == intention
    assert resultat.confidence == 0.98
    appel_llm.assert_not_called()


def test_extraction_du_profil_par_llm():
    donnees = {
        "intent": "donner_info_profil",
        "confidence": 0.95,
        "profile_patch": {
            "section_bac": "Sciences expérimentales",
            "moyenne": 15.5,
        },
        "reformulation_fr": None,
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees, ensure_ascii=False)
        )
    )

    classifier = IntentClassifier(appel_llm=appel_llm)

    resultat = classifier.classer(
        "Ma moyenne est 15.5 et ma section est sciences expérimentales."
    )

    assert resultat.intent == Intent.DONNER_INFO_PROFIL
    assert resultat.profile_patch is not None
    assert resultat.profile_patch.moyenne == 15.5
    assert (
        resultat.profile_patch.section_bac
        == "Sciences expérimentales"
    )

    appel_llm.assert_called_once()


def test_intention_hors_sujet_par_llm():
    donnees = {
        "intent": "hors_sujet",
        "confidence": 0.99,
        "profile_patch": None,
        "reformulation_fr": None,
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees)
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "Donne-moi une recette de gâteau."
    )

    assert resultat.intent == Intent.HORS_SUJET
    assert resultat.confidence == 0.99


def test_question_tunisienne_transmise_au_llm():
    question = "نحب نعرف شنوّة أحسن تكوين ليا"

    donnees = {
        "intent": "demande_orientation",
        "confidence": 0.92,
        "profile_patch": None,
        "reformulation_fr": "Je souhaite connaître la formation qui me convient.",
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees, ensure_ascii=False)
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(question)

    assert resultat.intent == Intent.DEMANDE_ORIENTATION
    assert resultat.reformulation_fr is not None

    messages = appel_llm.call_args.args[0]
    assert question in messages[1]["content"]


def test_question_vide():
    appel_llm = Mock()

    resultat = IntentClassifier(appel_llm=appel_llm).classer("   ")

    assert resultat.intent == Intent.INCERTAIN
    assert resultat.confidence == 0.0
    appel_llm.assert_not_called()


def test_json_llm_invalide():
    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte="Ce n'est pas du JSON."
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "Je cherche une formation adaptée."
    )

    assert resultat.intent == Intent.INCERTAIN
    assert resultat.confidence == 0.0


def test_intention_llm_inconnue():
    donnees = {
        "intent": "intention_inventee",
        "confidence": 0.99,
        "profile_patch": None,
        "reformulation_fr": None,
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees)
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "J'ai une question particulière."
    )

    assert resultat.intent == Intent.INCERTAIN


def test_confidence_llm_invalide():
    donnees = {
        "intent": "demande_orientation",
        "confidence": 1.5,
        "profile_patch": None,
        "reformulation_fr": None,
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees)
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "Je cherche une formation."
    )

    assert resultat.intent == Intent.INCERTAIN


def test_champ_profil_inconnu_refuse():
    donnees = {
        "intent": "donner_info_profil",
        "confidence": 0.95,
        "profile_patch": {
            "section_bac": "Sciences",
            "identifiant_candidat": 123,
        },
        "reformulation_fr": None,
    }

    appel_llm = Mock(
        return_value=SimpleNamespace(
            texte=json.dumps(donnees)
        )
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "Ma section est Sciences."
    )

    assert resultat.intent == Intent.INCERTAIN


def test_erreur_service_llm():
    appel_llm = Mock(
        side_effect=llm_service.LLMIndisponible()
    )

    resultat = IntentClassifier(appel_llm=appel_llm).classer(
        "Je cherche une formation adaptée à mon profil."
    )

    assert resultat.intent == Intent.INCERTAIN
    assert resultat.confidence == 0.0


def test_classifieur_par_defaut_en_mode_json(monkeypatch):
    recu = {}

    def faux(messages, **kwargs):
        recu.update(kwargs)
        return SimpleNamespace(texte=json.dumps({"intent": "salutation", "confidence": 0.9}))

    monkeypatch.setattr(llm_service, "appeler_llm", faux)

    resultat = IntentClassifier().classer("bobjour")

    assert resultat.intent == Intent.SALUTATION
    assert recu == {"format_json": True}
