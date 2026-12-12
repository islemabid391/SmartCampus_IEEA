"""Découpe les documents en passages et génère leurs embeddings (SA-45).

Depuis le dossier backend :
    python -m scripts.generer_passages --fichier brochure.pdf            # voir le découpage (sans modèle, sans base)
    python -m scripts.generer_passages --fichier brochure.pdf --embedding  # + appel réel du modèle d'embedding
    python -m scripts.generer_passages --version-id 3                    # une version importée → base
    python -m scripts.generer_passages --toutes                          # toutes les versions courantes → base

Code de sortie : 0 si tout a réussi, 1 sinon.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.services.decoupage_service import decouper_document
from app.services.extraction import extraire_document


def _apercu_fichier(chemin: Path, avec_embedding: bool) -> bool:
    extrait = extraire_document(chemin)
    if not extrait.est_exploitable:
        print(f"[ECHEC] {chemin.name} : extraction impossible")
        return False
    passages = decouper_document(extrait)
    tailles = [p.nb_caracteres for p in passages]
    print(f"{chemin.name} : {len(passages)} passages "
          f"(taille min {min(tailles, default=0)}, moyenne {sum(tailles) // max(1, len(tailles))}, "
          f"max {max(tailles, default=0)} caractères)\n")
    for p in passages:
        pages = f"p. {p.page_debut}" + (f"-{p.page_fin}" if p.page_fin not in (None, p.page_debut) else "")
        print(f"--- passage {p.ordre} | {pages} | {' > '.join(p.chemin) or '(sans titre)'} | {p.nb_caracteres} car.")
        print(p.texte, "\n")
    if avec_embedding and passages:
        from app.core.config import settings
        from app.services.embedding_service import EmbeddingError, generer_embeddings
        try:
            vecteurs = generer_embeddings([p.texte_a_vectoriser(chemin.stem) for p in passages])
        except EmbeddingError as exc:
            print(f"[ECHEC] embedding : {exc.message}")
            return False
        print(f"[OK] {len(vecteurs)} vecteurs de {len(vecteurs[0])} dimensions ({settings.embedding_model})")
    return True


def _en_base(version_id: int | None) -> bool:
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models.document import Document, VersionDocument
    from app.services.passage_service import generer_passages_version, passages_avec_source

    ok = True
    with SessionLocal() as db:
        requete = select(VersionDocument).join(Document, VersionDocument.document_id == Document.id)
        if version_id is not None:
            requete = requete.where(VersionDocument.id == version_id)
        else:
            requete = requete.where(VersionDocument.est_courante, Document.statut != "supprime")
        versions = db.scalars(requete.order_by(VersionDocument.id)).all()
        if not versions:
            print("Aucune version trouvée.")
            return False
        for version in versions:
            r = generer_passages_version(db, version)
            etat = "OK   " if r.reussi else "ECHEC"
            print(f"[{etat}] version {version.id} ({version.nom_fichier}) : "
                  f"{r.nb_passages} passages, {r.duree_ms} ms")
            for m in r.messages:
                print(f"    - {m}")
            if r.reussi:
                db.commit()
                for _, source in passages_avec_source(db, version.id)[:3]:
                    print(f"    exemple de source : {source['citation']}")
            else:
                db.rollback()
                ok = False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    groupe = parser.add_mutually_exclusive_group(required=True)
    groupe.add_argument("--fichier", type=Path, help="fichier PDF / DOCX / TXT à découper (aperçu)")
    groupe.add_argument("--version-id", type=int, help="version importée à indexer en base")
    groupe.add_argument("--toutes", action="store_true", help="toutes les versions courantes")
    parser.add_argument("--embedding", action="store_true", help="avec --fichier : appelle aussi le modèle")
    args = parser.parse_args(argv)

    if args.fichier:
        ok = _apercu_fichier(args.fichier, args.embedding)
    else:
        ok = _en_base(args.version_id)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())