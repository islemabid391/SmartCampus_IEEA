"""Contrôle du jeu de questions RAG (SA-57).

Usage (depuis la racine du dépôt) :   python evaluation/rag/valider_questions.py
Code de sortie 0 si le jeu est valide, 1 sinon.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

FICHIER = Path(__file__).parent / "data" / "questions_rag.json"
CATEGORIES = {"formations", "prerequis", "admission", "tarifs", "sans_reponse"}
COMPORTEMENTS = {"repondre", "repondre_partiellement", "reconnaitre_limite", "demander_precision"}
DIFFICULTES = {"facile", "moyen", "difficile"}
DOCUMENTS = {"Criteres_d_admission.pdf", "MPC-WEB.pdf", "marketing-FR-WEB.pdf"}
CHAMPS = {"id", "categorie", "difficulte", "question", "reponse_attendue", "comportement_attendu",
          "documents_attendus", "mots_cles", "mots_interdits", "etablissement"}


def valider(questions: list[dict]) -> list[str]:
    erreurs: list[str] = []
    ids = Counter(q.get("id") for q in questions)
    for q in questions:
        qid = q.get("id", "?")
        manquants = CHAMPS - q.keys()
        if manquants:
            erreurs.append(f"{qid}: champs manquants {sorted(manquants)}")
            continue
        if ids[qid] > 1:
            erreurs.append(f"{qid}: identifiant en double")
        if q["categorie"] not in CATEGORIES:
            erreurs.append(f"{qid}: catégorie inconnue {q['categorie']}")
        if q["comportement_attendu"] not in COMPORTEMENTS:
            erreurs.append(f"{qid}: comportement inconnu {q['comportement_attendu']}")
        if q["difficulte"] not in DIFFICULTES:
            erreurs.append(f"{qid}: difficulté inconnue {q['difficulte']}")
        if not q["question"].strip().endswith("?") or not q["reponse_attendue"].strip():
            erreurs.append(f"{qid}: question ou réponse attendue invalide")
        for motif in q["mots_cles"] + q["mots_interdits"] + q.get("preuves", []) + q.get("sujet", []):
            try:
                re.compile(motif)
            except re.error:
                erreurs.append(f"{qid}: expression régulière invalide {motif!r}")
        docs = q["documents_attendus"]
        if q["comportement_attendu"] in {"repondre", "repondre_partiellement"} and not docs:
            erreurs.append(f"{qid}: une réponse attendue doit citer au moins un document")
        if q["comportement_attendu"] == "reconnaitre_limite" and docs:
            erreurs.append(f"{qid}: une question sans réponse connue ne doit pas avoir de document attendu")
        if docs and q["comportement_attendu"] in {"repondre", "repondre_partiellement"} and not q.get("preuves"):
            erreurs.append(f"{qid}: « preuves » manquant (SA-58)")
        for d in docs:
            if d["fichier"] not in DOCUMENTS or not d["pages"] or not d["passage"].strip():
                erreurs.append(f"{qid}: document attendu invalide {d}")
    return erreurs


def main() -> int:
    questions = json.loads(FICHIER.read_text(encoding="utf-8"))
    erreurs = valider(questions)
    par_cat = Counter(q["categorie"] for q in questions)
    par_comp = Counter(q["comportement_attendu"] for q in questions)
    print(f"{len(questions)} questions | catégories : {dict(par_cat)} | comportements : {dict(par_comp)}")
    for e in erreurs:
        print("ERREUR", e)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
