"""Passages d'une version de document : extraction (SA-44) → découpage → embeddings (SA-45).

`generer_passages_version` remplace les passages d'une version par des passages neufs.
En cas d'échec (fichier illisible, modèle d'embedding injoignable...), les anciens
passages sont gardés : on ne vide jamais l'index à cause d'une panne.
Ne fait pas de commit : c'est la fonction appelante qui valide.
"""
import time
from dataclasses import dataclass, field

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import ChunkDocument, Document, VersionDocument
from app.services.decoupage_service import ConfigDecoupage, decouper_document
from app.services.embedding_service import EmbeddingError, generer_embeddings
from app.services.extraction import extraire_version


@dataclass
class ResultatPassages:
    version_id: int
    reussi: bool
    nb_passages: int = 0
    modele: str | None = None
    messages: list[str] = field(default_factory=list)
    duree_ms: int = 0


def generer_passages_version(
    db: Session,
    version: VersionDocument,
    http_client: httpx.Client | None = None,
    config: ConfigDecoupage | None = None,
) -> ResultatPassages:
    debut = time.perf_counter()

    def fin(resultat: ResultatPassages) -> ResultatPassages:
        resultat.duree_ms = int((time.perf_counter() - debut) * 1000)
        return resultat

    document = db.get(Document, version.document_id)
    extrait = extraire_version(version)
    messages = [a.message for a in extrait.alertes]
    if not extrait.est_exploitable:
        return fin(ResultatPassages(version.id, False, messages=messages or ["Extraction impossible."]))

    passages = decouper_document(extrait, config)
    if not passages:
        return fin(ResultatPassages(version.id, False, messages=messages + ["Aucun texte à découper."]))

    try:
        vecteurs = generer_embeddings([p.texte_a_vectoriser(document.titre) for p in passages], http_client)
    except EmbeddingError as exc:
        return fin(ResultatPassages(version.id, False, messages=messages + [exc.message]))

    db.execute(delete(ChunkDocument).where(ChunkDocument.version_id == version.id))
    db.add_all(
        ChunkDocument(
            version_id=version.id, ordre=p.ordre, numero_page=p.page_debut, numero_page_fin=p.page_fin,
            chemin_titres=p.chemin, texte=p.texte, nb_caracteres=p.nb_caracteres,
            modele_embedding=settings.embedding_model, embedding=v,
        )
        for p, v in zip(passages, vecteurs)
    )
    db.flush()
    return fin(ResultatPassages(version.id, True, len(passages), settings.embedding_model, messages))


# ------------------------------------------------------------------ source des passages

def _pages(chunk: ChunkDocument) -> str | None:
    if chunk.numero_page is None:
        return None
    if chunk.numero_page_fin in (None, chunk.numero_page):
        return f"p. {chunk.numero_page}"
    return f"p. {chunk.numero_page}-{chunk.numero_page_fin}"


def source_du_passage(chunk: ChunkDocument, version: VersionDocument, document: Document) -> dict:
    """Informations de source d'un passage : pour filtrer (SA-46) et citer la réponse (RAG)."""
    pages = _pages(chunk)
    section = " > ".join(chunk.chemin_titres or [])
    citation = f"{document.titre} ({version.nom_fichier}, version {version.numero_version})"
    citation += "".join(f", {x}" for x in (pages, section) if x)
    return {
        "chunk_id": chunk.id,
        "document_id": document.id,
        "titre_document": document.titre,
        "type_document": document.type_document,
        "etablissement_id": document.etablissement_id,
        "formation_id": document.formation_id,
        "version_id": version.id,
        "numero_version": version.numero_version,
        "nom_fichier": version.nom_fichier,
        "page_debut": chunk.numero_page,
        "page_fin": chunk.numero_page_fin,
        "section": section or None,
        "citation": citation,
    }


def passages_avec_source(db: Session, version_id: int) -> list[tuple[ChunkDocument, dict]]:
    lignes = db.execute(
        select(ChunkDocument, VersionDocument, Document)
        .join(VersionDocument, ChunkDocument.version_id == VersionDocument.id)
        .join(Document, VersionDocument.document_id == Document.id)
        .where(ChunkDocument.version_id == version_id)
        .order_by(ChunkDocument.ordre)
    ).all()
    return [(c, source_du_passage(c, v, d)) for c, v, d in lignes]