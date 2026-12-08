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


class RelanceImpossible(Exception):
    pass


def _autre_tache_en_attente(db: Session, tache: TacheSynchronisation) -> bool:
    return db.scalar(select(func.count()).select_from(TacheSynchronisation).where(
        TacheSynchronisation.document_id == tache.document_id,
        TacheSynchronisation.statut == "en_attente", TacheSynchronisation.id != tache.id)) > 0


def relancer_tache(db: Session, tache_id: int) -> TacheSynchronisation:
    """Remet une tâche en échec « en_attente » (compteur remis à zéro) pour que le worker la retraite.

    La même ligne est réutilisée : aucune tâche en double. Si une autre tâche attend déjà pour ce
    document, la relance est inutile (elle traitera la version courante) et on refuse.
    """
    tache = db.get(TacheSynchronisation, tache_id)
    if tache is None:
        raise RelanceImpossible("Tâche introuvable.")
    if tache.statut != "echec":
        raise RelanceImpossible("Seule une tâche en échec peut être relancée.")
    if _autre_tache_en_attente(db, tache):
        raise RelanceImpossible("Une autre tâche est déjà en attente pour ce document.")
    tache.statut, tache.nb_tentatives, tache.date_fin = "en_attente", 0, None
    db.commit()
    db.refresh(tache)
    return tache


def relancer_echecs(db: Session) -> list[TacheSynchronisation]:
    """Relance toutes les tâches en échec (une seule par document)."""
    relancees = []
    for tache in db.scalars(select(TacheSynchronisation).where(
            TacheSynchronisation.statut == "echec").order_by(TacheSynchronisation.id)).all():
        try:
            relancees.append(relancer_tache(db, tache.id))
        except RelanceImpossible:
            continue
    return relancees
