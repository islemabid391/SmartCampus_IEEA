"""Base vectorielle (SA-46) : alimentation et recherche de passages.

Routes réservées aux responsables : elles servent à alimenter la base et à vérifier
ce que le chatbot pourra retrouver. La recherche ne renvoie que des passages de
documents publiés (version courante), quel que soit l'utilisateur.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_responsable
from app.schemas.document import TypeDocument
from app.services.embedding_service import EmbeddingError
from app.services.indexation_service import traiter_taches
from app.services.recherche_service import rechercher_passages

router = APIRouter(tags=["Base vectorielle (RAG)"])


class SourcePassage(BaseModel):
    chunk_id: int
    document_id: int
    titre_document: str
    type_document: str
    etablissement_id: int
    formation_id: int | None
    version_id: int
    numero_version: int
    nom_fichier: str
    page_debut: int | None
    page_fin: int | None
    section: str | None
    citation: str


class PassageResponse(BaseModel):
    texte: str
    score: float
    source: SourcePassage


class BilanTacheResponse(BaseModel):
    tache_id: int
    document_id: int
    operation: str
    statut: str
    nb_chunks: int
    message: str | None


@router.get("/recherche", response_model=list[PassageResponse], dependencies=[Depends(require_responsable)])
def rechercher(
    q: str = Query(..., min_length=2, max_length=1000, description="Question en langage naturel"),
    k: int = Query(5, ge=1, le=20),
    etablissement_id: int | None = None,
    formation_id: int | None = None,
    type_document: TypeDocument | None = None,
    db: Session = Depends(get_db),
):
    try:
        trouves = rechercher_passages(
            db, q, k=k, etablissement_id=etablissement_id, formation_id=formation_id,
            type_document=type_document,
        )
    except EmbeddingError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, exc.message)
    return [PassageResponse(texte=p.texte, score=p.score, source=SourcePassage(**p.source)) for p in trouves]


@router.post("/documents/indexation", response_model=list[BilanTacheResponse],
             dependencies=[Depends(require_responsable)])
def indexer(db: Session = Depends(get_db)):
    """Exécute les tâches de synchronisation en attente (publication, nouvelle version, retrait)."""
    return [BilanTacheResponse(**vars(b)) for b in traiter_taches(db)]