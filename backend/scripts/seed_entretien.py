"""Charge la banque initiale de l'entretien (SA-78) : questions et critères par formation.

Depuis la racine du projet :
    docker compose exec backend python -m scripts.seed_entretien

Idempotent : une question (même énoncé) ou un critère (même nom) déjà présent pour une
formation n'est pas recréé. Les formations absentes de la base sont signalées et ignorées.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.catalogue import Formation
from app.models.entretien import CritereEvaluation, QuestionEntretien
from app.schemas.entretien import CritereCreate, QuestionCreate

FICHIER = Path(__file__).resolve().parents[1] / "seed" / "entretien" / "banque_questions.json"


def charger(db, donnees: dict) -> dict:
    bilan = {"formations": 0, "questions": 0, "criteres": 0, "ignorees": []}
    for code, questions in donnees["formations"].items():
        formation = db.scalar(select(Formation).where(Formation.code == code))
        if formation is None:
            bilan["ignorees"].append(code)
            continue
        bilan["formations"] += 1

        enonces = set(db.scalars(select(QuestionEntretien.enonce)
                                 .where(QuestionEntretien.formation_id == formation.id)))
        for brut in donnees["questions_communes"] + questions:
            question = QuestionCreate(**brut)                 # mêmes validations que l'API
            if question.enonce not in enonces:
                db.add(QuestionEntretien(formation_id=formation.id, **question.model_dump()))
                enonces.add(question.enonce)
                bilan["questions"] += 1

        noms = set(db.scalars(select(CritereEvaluation.nom)
                              .where(CritereEvaluation.formation_id == formation.id)))
        for brut in donnees["criteres_par_defaut"]:
            critere = CritereCreate(**brut)
            if critere.nom not in noms:
                db.add(CritereEvaluation(formation_id=formation.id, **critere.model_dump()))
                noms.add(critere.nom)
                bilan["criteres"] += 1
    db.commit()
    return bilan


def main() -> int:
    donnees = json.loads(FICHIER.read_text(encoding="utf-8"))
    with SessionLocal() as db:
        bilan = charger(db, donnees)
    print(f"Formations : {bilan['formations']}, questions ajoutées : {bilan['questions']}, "
          f"critères ajoutés : {bilan['criteres']}")
    if bilan["ignorees"]:
        print("Formations absentes de la base (ignorées) :", ", ".join(bilan["ignorees"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())