"""SA-34 - Lecture cote a cote des reponses (aucun appel au modele).

  python evaluation/llm/voir_cas.py TN-REF-01 TN-ADM-005     # ces questions + leur jumelle francaise
  python evaluation/llm/voir_cas.py --non-ok                 # toutes les reponses avec comprehension != ok
  python evaluation/llm/voir_cas.py --tag _qwen_v2 --non-ok  # meme chose pour la condition B (prompt v2)
"""
import csv
import io
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
RES, DATA = BASE / "results", BASE / "data"
TAG = "_qwen"


def lire(chemin):
    t = Path(chemin).read_text(encoding="utf-8-sig")
    return {r["id"]: r for r in csv.DictReader(io.StringIO(t), delimiter=";")}


def court(t, n=450):
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: n - 3] + "..."


def afficher(r, titre, cles=None):
    print(f"--- {titre} : {r['id']} | langue={r['langue']} | comprehension={r['comprehension']} | "
          f"comportement={r['comportement']} (attendu : {r['comportement_attendu']})")
    print("  QUESTION :", r["question"])
    print("  COMPRIS  :", court(r["intention_comprise"], 200))
    if cles is not None:
        print("  MOTS-CLES :", cles)
    print("  REPONSE  :", court(r["reponse"]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    tag = TAG
    if "--tag" in args:
        i = args.index("--tag")
        tag = args[i + 1]
        del args[i:i + 2]
    di = lire(RES / f"dialecte{tag}_a_annoter.csv")
    fr = lire(RES / f"fr{tag}_a_annoter.csv")
    qfr = {q["id"]: q for q in json.loads((DATA / "questions_fr.json").read_text(encoding="utf-8"))}
    if args == ["--non-ok"]:
        for nom, tab in (("FRANCAIS", fr), ("DIALECTE", di)):
            lignes = [r for r in tab.values() if r["comprehension"] != "ok"]
            print(f"===== {nom} : {len(lignes)} reponse(s) avec comprehension != ok =====")
            for r in lignes:
                afficher(r, nom)
                print()
        return
    for i in args:
        if i in di:
            r = di[i]
            jumeau = r.get("variante_de")
            print("=" * 100)
            afficher(r, "DIALECTE", qfr.get(jumeau, {}).get("mots_cles"))
            if jumeau in fr:
                afficher(fr[jumeau], "FRANCAIS JUMEAU")
            print("  ATTENDU  :", court(r["reponse_attendue"], 250))
        elif i in fr:
            print("=" * 100)
            afficher(fr[i], "FRANCAIS", qfr.get(i, {}).get("mots_cles"))
            print("  ATTENDU  :", court(fr[i]["reponse_attendue"], 250))
        else:
            print(f"Identifiant inconnu : {i}")


if __name__ == "__main__":
    main()