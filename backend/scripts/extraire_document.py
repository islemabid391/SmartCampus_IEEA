"""Teste l'extraction (SA-44) sur un ou plusieurs fichiers / dossiers.

Depuis le dossier backend :
    python -m scripts.extraire_document brochure.pdf              # résumé
    python -m scripts.extraire_document brochure.pdf --texte      # + texte par sections
    python -m scripts.extraire_document brochure.pdf --json       # sortie JSON complète
    python -m scripts.extraire_document ./docs_iit/               # audit d'un dossier

Code de sortie : 0 si tous les documents sont exploitables, 1 sinon.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.services.extraction import ConfigExtraction, extraire_document

EXTENSIONS = {".pdf", ".docx"}


def _fichiers(chemins: list[str]) -> list[Path]:
    resultat: list[Path] = []
    for c in chemins:
        p = Path(c)
        if p.is_dir():
            resultat += sorted(f for f in p.rglob("*") if f.suffix.lower() in EXTENSIONS)
        else:
            resultat.append(p)
    return resultat


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraction de texte PDF / DOCX (SA-44)")
    parser.add_argument("chemins", nargs="+", help="fichiers ou dossiers")
    parser.add_argument("--texte", action="store_true", help="affiche le texte par sections")
    parser.add_argument("--json", action="store_true", help="sortie JSON complète")
    parser.add_argument("--sans-ocr", action="store_true", help="désactive l'OCR (plus rapide)")
    parser.add_argument("--langues", default="fra+eng", help="langues OCR, ex. fra+ara+eng")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    config = ConfigExtraction(ocr_active=not args.sans_ocr, ocr_langues=args.langues)

    fichiers = _fichiers(args.chemins)
    if not fichiers:
        print("Aucun fichier PDF/DOCX trouvé.", file=sys.stderr)
        return 2

    tous_ok = True
    resultats = []
    for f in fichiers:
        try:
           r = extraire_document(f, config=config) 
        except OSError as exc:
            print(f"{f} : lecture impossible ({exc})", file=sys.stderr)
            tous_ok = False
            continue
        resultats.append(r)
        tous_ok &= r.est_exploitable
        if args.json:
            continue
        print(f"[{r.statut.value.upper():7}] {r.nom_fichier}  score={r.score_qualite:.2f}  "
              f"pages={r.nb_pages}  sections={len(r.sections)}  car.={r.nb_caracteres}  {r.duree_ms} ms")
        for a in r.avertissements:
            pages = f" (pages {a.pages})" if a.pages else ""
            print(f"    - {a.severite.value}: {a.code.value}{pages} — {a.message}")
        if args.texte:
            print("\n" + r.en_markdown() + "\n")
    if args.json:
        print(json.dumps([r.to_dict() for r in resultats], ensure_ascii=False, indent=2))
    return 0 if tous_ok else 1


if __name__ == "__main__":
    sys.exit(main())
