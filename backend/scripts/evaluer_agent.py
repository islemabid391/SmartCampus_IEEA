"""Évaluation de l'agent : router niveau 2 et activité réelle (étape 7 du plan).

Depuis la racine du projet :
    docker compose exec backend python -m scripts.evaluer_agent routage   # router niveau 2, sans LLM
    docker compose exec backend python -m scripts.evaluer_agent routage --llm   # avec le LLM en secours (besoins)
    docker compose exec backend python -m scripts.evaluer_agent journal   # activité réelle (journal_action)

Chaque commande affiche le rapport et l'écrit en Markdown (option --sortie).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.db.session import SessionLocal
from app.services.evaluation_agent import (
    charger_questions,
    evaluer_routage,
    metriques_routage,
    rapport_journal,
    rapport_routage,
    statistiques_journal,
)

QUESTIONS = Path(__file__).parent / "data" / "questions_agent.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("commande", choices=["routage", "journal"])
    parser.add_argument("--questions", default=str(QUESTIONS))
    parser.add_argument("--sortie", default=None, help="fichier Markdown (défaut : rapport_agent_<commande>.md)")
    parser.add_argument("--llm", action="store_true", help="routage : LLM en secours pour les besoins (Ollama requis)")
    args = parser.parse_args(argv)

    if args.commande == "routage":
        detecteur = None
        if args.llm:
            from app.agents.besoins import DetecteurBesoins
            detecteur = DetecteurBesoins()
        resultats = evaluer_routage(charger_questions(args.questions), detecteur)
        rapport = rapport_routage(resultats, metriques_routage(resultats))
    else:
        with SessionLocal() as db:
            rapport = rapport_journal(statistiques_journal(db))

    sortie = Path(args.sortie or f"rapport_agent_{args.commande}.md")
    sortie.write_text(rapport, encoding="utf-8")
    print(rapport)
    print(f"Rapport écrit dans {sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())