"""Teste l'extraction (SA-44) sur un ou plusieurs fichiers / dossiers.

Depuis le dossier backend :
    python -m scripts.extraire_document brochure.pdf              # résumé
    python -m scripts.extraire_document brochure.pdf --texte      # + texte par sections
    python -m scripts.extraire_document brochure.pdf --json       # sortie JSON complète
    python -m scripts.extraire_document ./docs_iit/               # audit d'un dossier
    python -m scripts.extraire_document --version-id 3            # document importé (SA-41/42)

Code de sortie : 0 si tous les documents sont exploitables, 1 sinon.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.services.extraction import ConfigExtraction, extraire_document, extraire_version

EXTENSIONS = {".pdf", ".docx", ".txt"}


def _fichiers(chemins: list[str]) -> list[Path]:
    resultat: list[Path] = []
    for c in chemins:
        p = Path(c)
        if p.is_dir():
            resultat += sorted(f for f in p.rglob("*") if f.suffix.lower() in EXTENSIONS)
        else:
            resultat.append(p)
    return resultat


def _afficher(r) -> None:
    print(f"[{r.statut.value.upper():7}] {r.nom_fichier}  score={r.score_qualite:.2f}  "
          f"pages={r.nb_pages}  sections={len(r.sections)}  car.={r.nb_caracteres}  {r.duree_ms} ms")
    for a in r.avertissements:
        pages = f" (pages {a.pages})" if a.pages else ""
        print(f"    - {a.severite.value}: {a.code.value}{pages} — {a.message}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraction de texte PDF / DOCX / TXT (SA-44)")
    parser.add_argument("chemins", nargs="*", help="fichiers ou dossiers")
    parser.add_argument("--version-id", type=int, action="append", default=[],
                        help="id d'une version de document importée (table version_document)")
    parser.add_argument("--texte", action="store_true", help="affiche le texte par sections")
    parser.add_argument("--json", action="store_true", help="sortie JSON complète")
    parser.add_argument("--sans-ocr", action="store_true", help="désactive l'OCR (plus rapide)")
    # pas de valeur par défaut ici : elle écraserait celle de ConfigExtraction
    # (avant : "fra+eng" -> l'arabe était lu comme des lettres latines)
    parser.add_argument("--langues", default=None,
                        help="langues OCR (défaut : celles de ConfigExtraction, fra+ara+eng)")
    args = parser.parse_args(argv)
    if not args.chemins and not args.version_id:
        parser.error("donnez au moins un fichier, un dossier ou --version-id")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    reglages = {"ocr_active": not args.sans_ocr}
    if args.langues:
        reglages["ocr_langues"] = args.langues
    config = ConfigExtraction(**reglages)

    fichiers = _fichiers(args.chemins)
    if not fichiers and not args.version_id:
        print("Aucun fichier PDF/DOCX/TXT trouvé.", file=sys.stderr)
        return 2

    tous_ok = True
    resultats = []
    for f in fichiers:
        try:
            resultats.append(extraire_document(f, config=config))
        except OSError as exc:
            print(f"{f} : lecture impossible ({exc})", file=sys.stderr)
            tous_ok = False
    if args.version_id:
        from app.db.session import SessionLocal
        from app.models.document import VersionDocument
        with SessionLocal() as db:
            for version_id in args.version_id:
                version = db.get(VersionDocument, version_id)
                if version is None:
                    print(f"version {version_id} introuvable", file=sys.stderr)
                    tous_ok = False
                    continue
                resultats.append(extraire_version(version, config=config))

    for r in resultats:
        tous_ok &= r.est_exploitable
        if not args.json:
            _afficher(r)
            if args.texte:
                print("\n" + r.en_markdown() + "\n")
    if args.json:
        print(json.dumps([r.to_dict() for r in resultats], ensure_ascii=False, indent=2))
    return 0 if tous_ok else 1


if __name__ == "__main__":
    sys.exit(main())