"""Suivi et reprise des traitements de synchronisation (SA-49)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import TacheSynchronisation

STATUTS = ("en_attente", "en_cours", "termine", "echec")


def recuperer_taches_bloquees(db: Session) -> int:
    """Remet en « echec » les tâches restées « en_cours » trop longtemps (serveur arrêté en plein travail).

    Elles seront retentées au passage suivant tant que `indexation_max_tentatives` n'est pas atteint.
    """
    limite = datetime.now(timezone.utc) - timedelta(seconds=settings.sync_delai_blocage_secondes)
    resultat = db.execute(
        update(TacheSynchronisation)
        .where(TacheSynchronisation.statut == "en_cours", TacheSynchronisation.date_debut < limite)
        .values(statut="echec", date_fin=datetime.now(timezone.utc),
                message_erreur="Traitement interrompu (délai dépassé).")
    )
    db.commit()
    return resultat.rowcount or 0


def compter_par_statut(db: Session) -> dict[str, int]:
    lignes = db.execute(
        select(TacheSynchronisation.statut, func.count()).group_by(TacheSynchronisation.statut)
    ).all()
    compte = {statut: 0 for statut in STATUTS}
    compte.update({statut: n for statut, n in lignes})
    return compte


def lister_taches(db: Session, statut: str | None = None, limite: int = 50) -> list[TacheSynchronisation]:
    requete = select(TacheSynchronisation).order_by(TacheSynchronisation.id.desc()).limit(limite)
    if statut:
        requete = requete.where(TacheSynchronisation.statut == statut)
    return list(db.scalars(requete).all())
