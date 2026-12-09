"""SA-57 : le jeu de questions de test du RAG est valide et couvre les sujets demandés."""
import importlib.util
import json
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
DOSSIER = RACINE / "evaluation" / "rag"

# Dans le conteneur Docker seul backend/ est monté : le dossier evaluation/ est alors absent.
pytestmark = pytest.mark.skipif(not DOSSIER.exists(), reason="dossier evaluation/ absent (conteneur)")


def _charger():
    spec = importlib.util.spec_from_file_location("valider_questions", DOSSIER / "valider_questions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    questions = json.loads((DOSSIER / "data" / "questions_rag.json").read_text(encoding="utf-8"))
    return module, questions


def test_jeu_de_questions_valide():
    module, questions = _charger()
    assert module.valider(questions) == []


def test_couvre_les_sujets_et_les_questions_sans_reponse():
    _, questions = _charger()
    categories = {q["categorie"] for q in questions}
    assert {"formations", "prerequis", "admission", "tarifs"} <= categories
    assert sum(q["comportement_attendu"] == "reconnaitre_limite" for q in questions) >= 5


def test_les_documents_attendus_existent():
    _, questions = _charger()
    for q in questions:
        for d in q["documents_attendus"]:
            assert (RACINE / "backend" / "docs_test" / d["fichier"]).exists(), d["fichier"]
