"""Tests de l'évaluation de l'agent (étape 7 du plan)."""

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.services import evaluation_agent as ev
from app.services.audit_service import journaliser

QUESTIONS = Path(__file__).resolve().parents[1] / "scripts" / "data" / "questions_agent.json"


def test_jeu_de_questions_valide():
    questions = ev.charger_questions(QUESTIONS)
    assert len(questions) >= 30
    assert {q["langue"] for q in questions} >= {"fr", "arabizi", "tunisien", "mixte"}
    assert {q["mode"] for q in questions} == {"direct", "react"}


def test_router_niveau_2_sur_le_jeu_d_evaluation():
    """Garde-fou de non-régression : toute modification des règles doit garder ce score."""
    resultats = ev.evaluer_routage(ev.charger_questions(QUESTIONS))
    metriques = ev.metriques_routage(resultats)
    assert metriques["erreurs"] == []
    assert metriques["exactitude_mode"] == 1.0 and metriques["rappel_react"] == 1.0


def test_metriques_comptent_les_erreurs():
    questions = [
        {"id": "A", "langue": "fr", "workflow": "rag", "question": "prix et conditions ?",
         "besoins": ["admission", "tarifs"], "mode": "react"},
        {"id": "B", "langue": "fr", "workflow": "rag", "question": "prix ?",
         "besoins": ["tarifs"], "mode": "react"},                  # attente volontairement fausse
    ]
    metriques = ev.metriques_routage(ev.evaluer_routage(questions))
    assert metriques["exactitude_mode"] == 0.5 and metriques["erreurs"] == ["B"]
    assert "❌" in ev.rapport_routage(ev.evaluer_routage(questions), metriques)


def test_questions_invalides(tmp_path):
    fichier = tmp_path / "q.json"
    fichier.write_text(json.dumps({"questions": [
        {"id": "X", "langue": "fr", "workflow": "rag", "question": "?", "besoins": [], "mode": "react"},
        {"id": "X", "langue": "fr", "workflow": "rag", "question": "?", "besoins": [], "mode": "react"},
    ]}), encoding="utf-8")
    with pytest.raises(ValueError):
        ev.charger_questions(fichier)


def test_statistiques_du_journal(db_session):
    debut = db_session.scalar(select(func.now()))        # début de la transaction du test
    journaliser(db_session, trace_id="t1", evenement="react_boucle", statut="besoins_couverts",
                details={"etapes": [{"outil": "a"}, {"outil": "b"}]})
    journaliser(db_session, trace_id="t1", evenement="execution_outil", statut="ok", outil="consulter_tarifs")
    journaliser(db_session, trace_id="t2", evenement="rag_correctif", statut="aucune_source_fiable")
    journaliser(db_session, trace_id="t3", evenement="verification_fraicheur", statut="divergent")
    db_session.flush()

    stats = ev.statistiques_journal(db_session, depuis=debut)
    assert stats["boucles_react"] == 1 and stats["etapes_moyennes"] == 2
    assert stats["arrets_react"] == {"besoins_couverts": 1}
    assert stats["outils_par_nom"] == {"consulter_tarifs": 1}
    assert stats["rag_correctif"] == {"aucune_source_fiable": 1}
    assert stats["verifications_fraicheur"] == {"divergent": 1}
    assert "Boucles ReAct : **1**" in ev.rapport_journal(stats)