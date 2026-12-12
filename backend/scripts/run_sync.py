"""Traitement de synchronisation hors serveur.

Usage (depuis backend/) :
  python -m scripts.run_sync          # un seul passage
  python -m scripts.run_sync --boucle # tourne en continu (Ctrl+C pour arrêter)
"""
import sys
import time

from app.core.config import settings
from app.services.sync_worker import passage_unique


def main() -> None:
    boucle = "--boucle" in sys.argv
    while True:
        n = passage_unique()
        print(f"{n} tâche(s) traitée(s)")
        if not boucle:
            return
        if n == 0:
            time.sleep(settings.sync_intervalle_secondes)


if __name__ == "__main__":
    main()
