"""Traitement automatique en arrière-plan des tâches de synchronisation (SA-49).

Un thread se réveille toutes les `sync_intervalle_secondes`, reprend les tâches bloquées,
puis traite les tâches en attente (extraction → passages → embeddings → base vectorielle).
Démarré par le serveur uniquement si SYNC_AUTO_ACTIVE=true.
"""
import logging
import threading

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.indexation_service import traiter_taches
from app.services.synchronisation_service import recuperer_taches_bloquees

logger = logging.getLogger("smartcampus.sync")


def passage_unique(session_factory=SessionLocal, http_client=None) -> int:
    """Un cycle complet ; renvoie le nombre de tâches traitées. Ne lève jamais d'exception."""
    try:
        with session_factory() as db:
            recuperer_taches_bloquees(db)
            bilans = traiter_taches(db, limite=settings.sync_taille_lot, http_client=http_client,
                                respecter_delai=True)
        for b in bilans:
            logger.info("Tâche %s (%s, document %s) : %s", b.tache_id, b.operation, b.document_id, b.statut)
        return len(bilans)
    except Exception:
        logger.exception("Passage de synchronisation interrompu")
        return 0


class SyncWorker:
    def __init__(self, session_factory=SessionLocal):
        self._session_factory = session_factory
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def actif(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def demarrer(self) -> None:
        if self.actif:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._boucle, name="sync-worker", daemon=True)
        self._thread.start()

    def arreter(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        self._thread = None

    def _boucle(self) -> None:
        logger.info("Worker de synchronisation démarré")
        while not self._stop.is_set():
            traitees = passage_unique(self._session_factory)
            if traitees == 0:                             # rien à faire : on attend avant de revérifier
                self._stop.wait(settings.sync_intervalle_secondes)
        logger.info("Worker de synchronisation arrêté")


worker = SyncWorker()
