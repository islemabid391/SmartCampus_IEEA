"""Alimentation de la base vectorielle (SA-46) à partir des tâches de synchronisation.

Chaque publication, nouvelle version ou retrait d'un document (SA-42) crée une ligne
dans `tache_synchronisation`. `traiter_taches` les exécute dans l'ordre :
- ajout / modification : (re)calcule les passages de la version courante (SA-45)
  et supprime ceux des anciennes versions ;
- suppression : supprime tous les passages du document.
Une tâche en échec (ex. Ollama arrêté) est retentée au passage suivant, jusqu'à
`indexation_max_tentatives`.
"""
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import ChunkDocument, Document, TacheSynchronisation, VersionDocument
from app.services.passage_service import generer_passages_version


@dataclass
class BilanTache:
    tache_id: int
    document_id: int
    operation: str
    statut: str
    nb_chunks: int = 0
    message: str | None = None


def _supprimer_passages(db: Session, document_id: int, sauf_version_id: int | None = None) -> None:
    versions = select(VersionDocument.id).where(VersionDocument.document_id == document_id)
    if sauf_version_id is not None:
        versions = versions.where(VersionDocument.id != sauf_version_id)
    db.execute(delete(ChunkDocument).where(ChunkDocument.version_id.in_(versions)))


def _executer(db: Session, tache: TacheSynchronisation, http_client) -> tuple[bool, int, str | None]:
    if tache.type_operation == "suppression":
        _supprimer_passages(db, tache.document_id)
        return True, 0, None

    document = db.get(Document, tache.document_id)
    if document is None or document.statut_publication != "publie" or document.statut != "actif":
        # retiré ou supprimé depuis la création de la tâche : rien à indexer, on nettoie
        _supprimer_passages(db, tache.document_id)
        return True, 0, None
    version = db.scalar(select(VersionDocument).where(
        VersionDocument.document_id == tache.document_id, VersionDocument.est_courante.is_(True)))
    if version is None:
        return False, 0, "Version courante introuvable."
    resultat = generer_passages_version(db, version, http_client=http_client)
    if not resultat.reussi:
        return False, 0, " ; ".join(resultat.messages)[:1000] or "Échec de l'indexation."
    _supprimer_passages(db, document.id, sauf_version_id=version.id)
    return True, resultat.nb_passages, None


def reclamer_tache(db: Session, tache_id: int) -> TacheSynchronisation | None:
    """Passe une tâche à « en_cours » de façon atomique (sûr avec plusieurs workers).

    Renvoie None si la tâche n'est plus à traiter (déjà prise ou terminée).
    """
    reclame = db.execute(
        update(TacheSynchronisation)
        .where(TacheSynchronisation.id == tache_id, or_(
            TacheSynchronisation.statut == "en_attente",
            (TacheSynchronisation.statut == "echec")
            & (TacheSynchronisation.nb_tentatives < settings.indexation_max_tentatives),
        ))
        .values(statut="en_cours", nb_tentatives=TacheSynchronisation.nb_tentatives + 1,
                date_debut=datetime.now(timezone.utc), date_fin=None)
        .returning(TacheSynchronisation.id)
    ).scalar_one_or_none()
    db.commit()
    if reclame is None:
        return None
    db.expire_all()
    return db.get(TacheSynchronisation, tache_id)


def _echec_a_retenter():
    return (TacheSynchronisation.statut == "echec") & (
        TacheSynchronisation.nb_tentatives < settings.indexation_max_tentatives)


def traiter_taches(db: Session, limite: int | None = None,
                   http_client: httpx.Client | None = None,
                   respecter_delai: bool = False) -> list[BilanTache]:
    """Exécute les tâches en attente (et les échecs à retenter), une transaction par tâche.

    Avec `respecter_delai` (worker automatique, SA-50), un échec n'est retenté qu'après
    `sync_delai_reprise_secondes` × 2^(tentatives-1) : on laisse le temps à Ollama de revenir.
    """
    echec = _echec_a_retenter()
    if respecter_delai:
        attente = (settings.sync_delai_reprise_secondes
                   * func.power(2, func.greatest(TacheSynchronisation.nb_tentatives - 1, 0)))
        echec = echec & (TacheSynchronisation.date_fin
                         <= func.now() - attente * text("interval '1 second'"))
    requete = (
        select(TacheSynchronisation)
        .where(or_(TacheSynchronisation.statut == "en_attente", echec))
        .order_by(TacheSynchronisation.id)
    )
    if limite:
        requete = requete.limit(limite)
    bilans: list[BilanTache] = []
    for tache_id in db.scalars(requete.with_only_columns(TacheSynchronisation.id)).all():
        tache = reclamer_tache(db, tache_id)
        if tache is None:                                 # prise par un autre worker
            continue
        try:
            ok, nb, message = _executer(db, tache, http_client)
        except Exception as exc:                          # on ne bloque pas les tâches suivantes
            db.rollback()
            ok, nb, message = False, 0, f"Erreur inattendue : {type(exc).__name__}"
        tache = db.get(TacheSynchronisation, tache_id)
        tache.statut = "termine" if ok else "echec"
        tache.nb_chunks = nb
        tache.message_erreur = message
        tache.date_fin = datetime.now(timezone.utc)
        db.commit()
        bilans.append(BilanTache(tache.id, tache.document_id, tache.type_operation, tache.statut, nb, message))
    return bilans