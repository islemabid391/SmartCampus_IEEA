"""Recherche de passages dans la base vectorielle (SA-46).

Seuls les passages VISIBLES peuvent sortir d'une recherche :
- document publié (statut_publication = 'publie') et actif (statut = 'actif') ;
- version courante du document (une ancienne version n'est jamais citée) ;
- embedding calculé avec le modèle configuré (on ne compare pas des vecteurs de modèles différents).
Ces règles sont dans la requête SQL elle-même : retirer ou dépublier un document le cache
immédiatement, sans attendre la réindexation.
"""
from dataclasses import dataclass

import httpx
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalogue import Formation
from app.models.document import ChunkDocument, Document, VersionDocument
from app.services.embedding_service import generer_embeddings
from app.services.passage_service import source_du_passage


@dataclass
class PassageTrouve:
    texte: str
    score: float          # similarité cosinus : 1 = même sens, 0 = sans rapport
    source: dict


def conditions_de_visibilite() -> list:
    """Conditions SQL d'un passage autorisé (réutilisables par le chat RAG)."""
    return [
        Document.statut_publication == "publie",
        Document.statut == "actif",
        VersionDocument.est_courante.is_(True),
        ChunkDocument.embedding.is_not(None),
        ChunkDocument.modele_embedding == settings.embedding_model,
    ]


def rechercher_passages(
    db: Session,
    question: str,
    k: int | None = None,
    etablissement_id: int | None = None,
    formation_id: int | None = None,
    type_document: str | None = None,
    score_min: float | None = None,
    http_client: httpx.Client | None = None,
) -> list[PassageTrouve]:
    """Les `k` passages autorisés les plus proches de la question, du plus proche au moins proche.

    formation_id : passages de cette formation ET documents généraux (sans formation) du même
    établissement, car un règlement général concerne aussi chaque formation.
    """
    question = (question or "").strip()
    if not question:
        return []
    k = max(1, min(k or settings.rag_nb_resultats, 50))
    score_min = settings.rag_score_min if score_min is None else score_min

    vecteur = generer_embeddings([question], http_client)[0]
    distance = ChunkDocument.embedding.cosine_distance(vecteur).label("distance")
    requete = (
        select(ChunkDocument, VersionDocument, Document, distance)
        .join(VersionDocument, ChunkDocument.version_id == VersionDocument.id)
        .join(Document, VersionDocument.document_id == Document.id)
        .where(*conditions_de_visibilite())
    )
    if etablissement_id is not None:
        requete = requete.where(Document.etablissement_id == etablissement_id)
    if formation_id is not None:
        etab_formation = db.scalar(select(Formation.etablissement_id).where(Formation.id == formation_id))
        requete = requete.where(or_(
            Document.formation_id == formation_id,
            # documents généraux (sans formation) du même établissement seulement
            (Document.formation_id.is_(None)) & (Document.etablissement_id == etab_formation),
        ))
    if type_document is not None:
        requete = requete.where(Document.type_document == type_document)
    requete = requete.order_by(distance).limit(k)

    # l'index HNSW lit plus de candidats quand beaucoup de passages sont filtrés (non publiés)
    db.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, k * 10)}"))
    resultats = []
    for chunk, version, document, dist in db.execute(requete).all():
        score = round(1.0 - float(dist), 4)
        if score < score_min:
            continue
        resultats.append(PassageTrouve(chunk.texte, score, source_du_passage(chunk, version, document)))
    return resultats