"""Évaluation du RAG avec le jeu de questions SA-57 (SA-58).

Depuis le dossier backend, dans le conteneur :
    docker compose cp evaluation/rag/data/questions_rag.json backend:/tmp/questions_rag.json   (une fois, depuis la racine)
    docker compose exec backend python -m scripts.evaluer_rag couverture          # découpage seul, sans Ollama
    docker compose exec backend python -m scripts.evaluer_rag indexer             # indexe les 3 PDF de test (Ollama + bge-m3)
    docker compose exec backend python -m scripts.evaluer_rag recherche           # pertinence des passages (+ seuils)
    docker compose exec backend python -m scripts.evaluer_rag recherche --decoupages   # compare plusieurs découpages
    docker compose exec backend python -m scripts.evaluer_rag reponses --limite 10     # qualité des réponses (LLM) ; --ids ADM-007,ADM-010 pour certaines questions
    docker compose exec backend python -m scripts.evaluer_rag nettoyer            # supprime les documents « [EVAL SA-58] »

Chaque commande écrit un rapport Markdown (option --sortie, par défaut rapport_rag_<commande>.md).
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from app.services.decoupage_service import ConfigDecoupage, decouper_document
from app.services.evaluation_rag import (
    KS, a_une_source, analyse_seuils, couverture_decoupage, evaluer_recherche, juger_reponse,
    metriques_recherche,
)

PREFIXE = "[EVAL SA-58]"
DOSSIER_PDF = Path(__file__).resolve().parents[1] / "docs_test"
DOCUMENTS = {   # fichier -> (établissement, type de document)
    "Criteres_d_admission.pdf": ("IIT", "reglement"),
    "MPC-WEB.pdf": ("ISB", "brochure"),
    "marketing-FR-WEB.pdf": ("ISB", "brochure"),
}
CONFIGS = {
    "défaut (900/1400/200)": ConfigDecoupage(),
    "petit (500/800/100)": ConfigDecoupage(500, 800, 100, 150),
    "moyen (700/1100/150)": ConfigDecoupage(700, 1100, 150, 200),
    "grand (1200/1800/250)": ConfigDecoupage(1200, 1800, 250, 300),
}
CANDIDATS_QUESTIONS = [Path("/tmp/questions_rag.json"),
                       Path(__file__).resolve().parents[2] / "evaluation" / "rag" / "data" / "questions_rag.json"]


def charger_questions(chemin: str | None) -> list[dict]:
    for c in ([Path(chemin)] if chemin else CANDIDATS_QUESTIONS):
        if c.exists():
            return json.loads(c.read_text(encoding="utf-8"))
    raise SystemExit("Fichier de questions introuvable : copiez questions_rag.json dans /tmp/ (voir l'aide) "
                     "ou donnez --questions.")


def pct(x: float | None) -> str:
    return "—" if x is None else f"{100 * x:.0f} %"


# ------------------------------------------------------------------------ couverture (sans base)

def commande_couverture(args) -> str:
    from app.services.extraction import extraire_document
    questions = [q for q in charger_questions(args.questions) if a_une_source(q)]
    extraits = {}
    for nom in DOCUMENTS:
        print(f"Extraction de {nom} (OCR : quelques dizaines de secondes)…", flush=True)
        extraits[nom] = extraire_document(DOSSIER_PDF / nom)
    lignes = ["# Couverture du découpage (SA-58)", "",
              f"{len(questions)} questions avec réponse dans le corpus. « Dans le corpus » : chaque preuve figure dans "
              "un passage du bon fichier (sinon l'extraction l'a perdue). « Dans un passage » : toutes les preuves "
              "sont réunies dans un même passage (questions à plusieurs passages exclues).", "",
              "| Découpage | Passages | Fragments < 50 car. | Dans le corpus | Dans un passage |", "|---|---|---|---|---|"]
    perdus: dict[str, list[str]] = {}
    for nom_cfg, cfg in CONFIGS.items():
        chunks = []
        for fichier, doc in extraits.items():
            for p in decouper_document(doc, cfg):
                chunks.append({"fichier": fichier, "page_debut": p.page_debut, "page_fin": p.page_fin,
                               "texte": p.texte_a_vectoriser(Path(fichier).stem)})
        res = [(q, couverture_decoupage(q, chunks)) for q in questions]
        simples = [(q, r) for q, r in res if not r["multi_passages"]]
        corpus = sum(r["dans_le_corpus"] for _, r in res)
        un = sum(r["dans_un_passage"] for _, r in simples)
        lignes.append(f"| {nom_cfg} | {len(chunks)} | {sum(len(c['texte']) < 50 for c in chunks)} | "
                      f"{corpus}/{len(res)} | {un}/{len(simples)} |")
        perdus[nom_cfg] = ([q["id"] for q, r in res if not r["dans_le_corpus"]]
                           + [q["id"] + " (coupée)" for q, r in simples
                              if r["dans_le_corpus"] and not r["dans_un_passage"]])
    lignes += ["", "## Questions non couvertes", ""] + [f"- **{n}** : {', '.join(v) or 'aucune'}" for n, v in perdus.items()]
    return "\n".join(lignes)


# ------------------------------------------------------------------------ base de données

def _responsable(db, code: str):
    from sqlalchemy import select
    from app.models.catalogue import Etablissement
    from app.models.utilisateur import Utilisateur
    etab = db.scalar(select(Etablissement).where(Etablissement.code == code))
    user = db.scalar(select(Utilisateur).where(
        Utilisateur.role == "responsable", Utilisateur.etablissement_id == etab.id)) if etab else None
    if user is None:
        raise SystemExit(f"Aucun responsable pour {code} : lancez d'abord python -m scripts.seed")
    return user


def _documents_eval(db):
    from sqlalchemy import select
    from app.models.document import Document
    return db.scalars(select(Document).where(Document.titre.startswith(PREFIXE))).all()


def nettoyer(db) -> int:
    from app.models.document import VersionDocument
    from sqlalchemy import select
    from app.services import stockage_service
    docs = _documents_eval(db)
    for d in docs:
        for v in db.scalars(select(VersionDocument).where(VersionDocument.document_id == d.id)):
            stockage_service.supprimer_fichier(v.url_fichier)
        db.delete(d)
    db.commit()
    return len(docs)


def indexer(db, config: ConfigDecoupage | None = None) -> None:
    from fastapi import UploadFile
    from app.services import document_service
    from app.services.indexation_service import traiter_taches
    nettoyer(db)
    for fichier, (code, type_doc) in DOCUMENTS.items():
        contenu = (DOSSIER_PDF / fichier).read_bytes()
        doc = document_service.creer_document(
            db, _responsable(db, code), UploadFile(file=io.BytesIO(contenu), filename=fichier),
            f"{PREFIXE} {Path(fichier).stem}", type_doc)
        document_service.publier_document(db, doc)
    for b in traiter_taches(db):
        print(f"[{b.statut:8}] document {b.document_id} : {b.nb_chunks} passages {b.message or ''}")
        if b.statut == "echec":
            raise SystemExit("Indexation en échec : Ollama est-il démarré, avec le modèle bge-m3 ?")


def reindexer(db, config: ConfigDecoupage) -> int:
    from app.services import document_service
    from app.services.passage_service import generer_passages_version
    total = 0
    for doc in _documents_eval(db):
        version = document_service.version_courante(db, doc)
        r = generer_passages_version(db, version, config=config)
        if not r.reussi:
            raise SystemExit(f"Réindexation impossible : {' ; '.join(r.messages)}")
        total += r.nb_passages
    db.commit()
    return total


def mesurer_recherche(db, questions: list[dict], k_max: int = max(KS)):
    from app.services.recherche_service import rechercher_passages
    resultats, details = [], {}
    for q in questions:
        passages = rechercher_passages(db, q["question"], k=k_max, score_min=0.0)
        resultats.append(evaluer_recherche(q, passages))
        details[q["id"]] = [(p.source["nom_fichier"], p.source["page_debut"], p.score) for p in passages[:3]]
    return resultats, details


def commande_recherche(args, db) -> str:
    questions = charger_questions(args.questions)
    if not _documents_eval(db):
        raise SystemExit("Aucun document d'évaluation : lancez d'abord la commande « indexer ».")
    configs = CONFIGS if args.decoupages else {"défaut (900/1400/200)": ConfigDecoupage()}
    lignes = ["# Qualité de la recherche (SA-58)", "",
              "« Source » : un des k premiers passages vient du bon fichier et de la bonne page. "
              "« Contenu » : un des k premiers passages contient toutes les preuves.", "",
              "| Découpage | Passages | " + " | ".join(f"Source@{k}" for k in KS) + " | "
              + " | ".join(f"Contenu@{k}" for k in (3, 5)) + " | MRR |",
              "|---|---|" + "---|" * (len(KS) + 3)]
    derniers = None
    for nom, cfg in configs.items():
        nb = reindexer(db, cfg)
        resultats, details = mesurer_recherche(db, questions)
        par_id = {q["id"]: q for q in questions}
        avec = [r for r in resultats if a_une_source(par_id[r.question_id])]
        m = metriques_recherche(avec)
        lignes.append(f"| {nom} | {nb} | " + " | ".join(pct(m.hit_source[k]) for k in KS) + " | "
                      + " | ".join(pct(m.hit_contenu[k]) for k in (3, 5)) + f" | {m.mrr:.2f} |")
        if nom.startswith("défaut") or derniers is None:
            derniers = (nom, resultats, details, par_id)
    if args.decoupages:
        reindexer(db, ConfigDecoupage())          # on remet le découpage par défaut
    nom, resultats, details, par_id = derniers
    avec = [r for r in resultats if a_une_source(par_id[r.question_id])]
    sans = [r for r in resultats if par_id[r.question_id]["comportement_attendu"] == "reconnaitre_limite"]
    lignes += ["", f"## Seuil de score minimal (RAG_SCORE_MIN) — découpage {nom}", "",
               "Rappel : bonnes sources conservées. Abstention : questions sans réponse qui ne remontent plus aucun passage.", "",
               "| Seuil | Rappel | Abstention |", "|---|---|---|"]
    lignes += [f"| {s['seuil']:.2f} | {pct(s['rappel'])} | {pct(s['abstention'])} |" for s in analyse_seuils(avec, sans)]
    lignes += ["", "## Questions dont la bonne source n'est pas dans les 10 premiers passages", ""]
    ratees = [r for r in avec if r.rang_source is None]
    lignes += [f"- **{r.question_id}** {par_id[r.question_id]['question']} → trouvé : {details[r.question_id]}" for r in ratees] or ["Aucune."]
    lignes += ["", "## Meilleur score des questions sans réponse", ""]
    lignes += [f"- {r.question_id} : {r.meilleur_score}" for r in sans]
    return "\n".join(lignes)


def commande_reponses(args, db) -> str:
    from app.services import llm_service
    from app.services.chat_service import construire_messages
    from app.services.contexte_service import formater_passages_officiels
    from app.services.recherche_service import rechercher_passages
    questions = charger_questions(args.questions)
    if args.ids:
        voulus = {i.strip() for i in args.ids.split(",")}
        questions = [q for q in questions if q["id"] in voulus]
    if args.limite:
        questions = questions[: args.limite]
    lignes_ok, details = [], []
    par_cat: dict[str, list[bool]] = defaultdict(list)
    for q in questions:
        passages = rechercher_passages(db, q["question"], k=args.k, score_min=args.score_min)
        contexte = formater_passages_officiels(passages, max_chars=args.max_caracteres)
        if args.catalogue:
            from app.services.chat_service import construire_contexte_officiel
            contexte = "\n\n".join(x for x in (construire_contexte_officiel(db, q["question"]), contexte) if x)
        debut = time.perf_counter()
        try:
            texte = llm_service.appeler_llm(construire_messages(q["question"], [], None, contexte_officiel=contexte)).texte
            erreur = None
        except llm_service.LLMError as exc:
            texte, erreur = "", exc.message_par_defaut
        jugement = juger_reponse(q, texte)
        par_cat[q["categorie"]].append(jugement["reussi"])
        details.append((q, texte, jugement, erreur, round(time.perf_counter() - debut)))
        print(f"{'OK ' if jugement['reussi'] else 'KO '} {q['id']} ({details[-1][4]} s)", flush=True)
    lignes = ["# Qualité des réponses (SA-58)", "",
              f"{len(questions)} questions, passages RAG seuls{' + catalogue' if args.catalogue else ''} "
              f"(k={args.k or 'défaut'}, score min={args.score_min if args.score_min is not None else 'défaut'}, "
              f"max caractères={args.max_caracteres or 'défaut'}). Jugement automatique "
              "(mots-clés / mots interdits) à compléter par une relecture humaine.", "",
              "| Catégorie | Réussies |", "|---|---|"]
    lignes += [f"| {c} | {sum(v)}/{len(v)} ({pct(sum(v) / len(v))}) |" for c, v in sorted(par_cat.items())]
    lignes += ["", "## Échecs", ""]
    for q, texte, j, erreur, _ in details:
        if not j["reussi"]:
            lignes.append(f"- **{q['id']}** {q['question']}\n  - attendu : {q['reponse_attendue']}\n"
                          f"  - obtenu : {(erreur or texte)[:400]!r}\n  - interdits trouvés : {j['interdits']}")
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("commande", choices=["couverture", "indexer", "recherche", "reponses", "nettoyer"])
    parser.add_argument("--questions", help="chemin du fichier questions_rag.json")
    parser.add_argument("--sortie", help="fichier du rapport Markdown")
    parser.add_argument("--decoupages", action="store_true", help="recherche : compare plusieurs découpages")
    parser.add_argument("--limite", type=int, help="reponses : nombre maximum de questions")
    parser.add_argument("--ids", help="reponses : identifiants séparés par des virgules (ex. ADM-007,ADM-010)")
    parser.add_argument("--k", type=int, help="reponses : nombre de passages récupérés (défaut : RAG_NB_RESULTATS)")
    parser.add_argument("--score-min", type=float, help="reponses : seuil de score (défaut : RAG_SCORE_MIN)")
    parser.add_argument("--max-caracteres", type=int, help="reponses : taille des extraits dans le prompt")
    parser.add_argument("--catalogue", action="store_true", help="reponses : ajoute le catalogue officiel au contexte")
    args = parser.parse_args(argv)

    if args.commande == "couverture":
        rapport = commande_couverture(args)
    else:
        from app.db.session import SessionLocal
        from app.services.embedding_service import EmbeddingError
        with SessionLocal() as db:
            try:
                if args.commande == "nettoyer":
                    print(f"{nettoyer(db)} document(s) d'évaluation supprimé(s).")
                    return 0
                if args.commande == "indexer":
                    indexer(db)
                    print("Documents d'évaluation indexés.")
                    return 0
                rapport = commande_recherche(args, db) if args.commande == "recherche" else commande_reponses(args, db)
            except EmbeddingError as exc:
                print(f"[ECHEC] {exc.message} — Ollama est-il démarré, avec bge-m3 ?")
                return 1
    sortie = Path(args.sortie or f"rapport_rag_{args.commande}.md")
    sortie.write_text(rapport, encoding="utf-8")
    print(rapport)
    print(f"\nRapport écrit dans {sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
