"""Recherche de passages dans la base vectorielle (SA-46 / SA-53).

Seuls les passages VISIBLES et AUTORISÉS peuvent sortir d'une recherche :
- document publié (statut_publication = 'publie') et actif (statut = 'actif') ;
- formation associée publiée (ou document général sans formation) ;
- version courante du document (une ancienne version n'est jamais citée) ;
- embedding calculé avec le modèle configuré.

Ces règles sont dans la requête SQL elle-même : retirer ou dépublier un document
le cache immédiatement, sans attendre la réindexation.
"""

from dataclasses import dataclass
import re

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
    score: float  # similarité cosinus : 1 = même sens, 0 = sans rapport
    source: dict


def _normaliser_texte(texte: str) -> str:
    """Normalise un texte pour détecter les doublons exacts ou quasi identiques."""
    return re.sub(r"\s+", " ", (texte or "").strip().lower())


def conditions_de_visibilite() -> list:
    """Conditions SQL d'un passage publié et autorisé (réutilisables par le RAG)."""
    return [
        Document.statut_publication == "publie",
        Document.statut == "actif",
        or_(
            Document.formation_id.is_(None),
            Formation.statut_publication == "publie",
        ),
        VersionDocument.est_courante.is_(True),
        ChunkDocument.embedding.is_not(None),
        ChunkDocument.modele_embedding == settings.embedding_model,
    ]


def _dedupliquer_passages(candidats: list[PassageTrouve], limite: int) -> list[PassageTrouve]:
    """Supprime les doublons (par chunk_id et par texte normalisé) en gardant le meilleur score."""
    vus_chunks: set[int | None] = set()
    vus_textes: set[str] = set()
    uniques: list[PassageTrouve] = []

    for passage in candidats:
        chunk_id = passage.source.get("chunk_id")
        empreinte_texte = _normaliser_texte(passage.texte)

        if chunk_id is not None and chunk_id in vus_chunks:
            continue
        if empreinte_texte and empreinte_texte in vus_textes:
            continue

        if chunk_id is not None:
            vus_chunks.add(chunk_id)
        if empreinte_texte:
            vus_textes.add(empreinte_texte)

        uniques.append(passage)
        if len(uniques) >= limite:
            break

    return uniques


def rechercher_passages(
    db: Session,
    question: str,
    k: int | None = None,
    etablissement_id: int | None = None,
    formation_id: int | None = None,
    type_document: str | None = None,
    score_min: float | None = None,
    http_client: httpx.Client | None = None,
    types_documents: list[str] | None = None,
) -> list[PassageTrouve]:
    """Retourne jusqu'à `k` passages publiés, autorisés et dédupliqués, triés par pertinence.

    `formation_id` inclut les passages de cette formation ET les documents généraux
    (sans formation) du même établissement.
    """
    question = (question or "").strip()
    if not question or types_documents == []:      # SA-67 : aucune source documentaire autorisée
        return []

    k = max(1, min(k or settings.rag_nb_resultats, 50))
    seuil = settings.rag_score_min if score_min is None else score_min
    candidats_sql = min(max(k * 3, k + 10), 100)

    vecteur = generer_embeddings([question], http_client)[0]
    distance = ChunkDocument.embedding.cosine_distance(vecteur).label("distance")

    requete = (
        select(ChunkDocument, VersionDocument, Document, distance)
        .join(VersionDocument, ChunkDocument.version_id == VersionDocument.id)
        .join(Document, VersionDocument.document_id == Document.id)
        .outerjoin(Formation, Document.formation_id == Formation.id)
        .where(*conditions_de_visibilite())
    )

    if etablissement_id is not None:
        requete = requete.where(Document.etablissement_id == etablissement_id)

    if formation_id is not None:
        etab_formation = db.scalar(
            select(Formation.etablissement_id).where(Formation.id == formation_id)
        )
        requete = requete.where(
            or_(
                Document.formation_id == formation_id,
                (Document.formation_id.is_(None))
                & (Document.etablissement_id == etab_formation),
            )
        )

    if type_document is not None:
        requete = requete.where(Document.type_document == type_document)

    if types_documents is not None:                  # SA-67 : types autorisés pour l'agent
        requete = requete.where(Document.type_document.in_(types_documents))
    requete = requete.order_by(distance).limit(candidats_sql)
    db.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, candidats_sql * 4)}"))

    candidats: list[PassageTrouve] = []
    for chunk, version, document, dist in db.execute(requete).all():
        score = round(1.0 - float(dist), 4)
        if score < seuil:
            continue
        candidats.append(
            PassageTrouve(
                texte=chunk.texte,
                score=score,
                source=source_du_passage(chunk, version, document),
            )
        )

    return _dedupliquer_passages(candidats, k)