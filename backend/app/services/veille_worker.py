"""Lancement automatique de la veille des sites officiels (architecture révision 3, §12.5).

Actif seulement si VEILLE_AUTO_ACTIVE=true : un passage tous les
`veille_intervalle_heures` (24 h par défaut), dans un fil d'exécution séparé.
"""
import logging
import threading

from app.core.config import settings
from app.db.session import SessionLocal
from app.services.veille_service import lancer_veille

logger = logging.getLogger("smartcampus.veille")


def passage_unique(session_factory=SessionLocal, http_client=None) -> bool:
    """Un passage de veille ; ne lève jamais d'exception."""
    try:
        with session_factory() as db:
            lancer_veille(db, http_client=http_client)
        return True
    except Exception:
        logger.exception("Passage de veille interrompu")
        return False


class VeilleWorker:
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
        self._thread = threading.Thread(target=self._boucle, name="veille-worker", daemon=True)
        self._thread.start()

    def arreter(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        self._thread = None

    def _boucle(self) -> None:
        logger.info("Veille automatique démarrée")
        while not self._stop.is_set():
            passage_unique(self._session_factory)
            self._stop.wait(settings.veille_intervalle_heures * 3600)
        logger.info("Veille automatique arrêtée")


veille_worker = VeilleWorker()