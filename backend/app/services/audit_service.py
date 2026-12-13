
"""Service de journalisation technique (SA-63).

La journalisation est best-effort : une erreur d'audit ne doit pas
annuler une opération métier.

Important : le service utilise un SAVEPOINT et ne réalise jamais
de rollback global sur la session métier.
"""

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models.journal_action import JournalAction


logger = logging.getLogger(__name__)


def journaliser(
    db: Session,
    *,
    trace_id: str,
    evenement: str,
    statut: str,
    outil: str | None = None,
    utilisateur_id: int | None = None,
    conversation_id: int | None = None,
    duree_ms: int | None = None,
    details: dict[str, Any] | None = None,
) -> bool:
    """Enregistre un événement sans effectuer de commit global.

    Retourne True si l'événement a été ajouté, False en cas d'échec.

    Les détails doivent rester techniques : ne jamais y placer de jeton,
    mot de passe, contenu de conversation ou donnée personnelle inutile.
    """

    if not trace_id or not evenement or not statut:
        logger.warning("Événement d'audit ignoré : champs obligatoires absents.")
        return False

    if duree_ms is not None and duree_ms < 0:
        logger.warning("Événement d'audit ignoré : durée négative.")
        return False

    try:
        entree = JournalAction(
            trace_id=trace_id[:64],
            evenement=evenement[:80],
            outil=outil[:80] if outil else None,
            statut=statut[:40],
            utilisateur_id=utilisateur_id,
            conversation_id=conversation_id,
            duree_ms=duree_ms,
            details=details,
        )

        # SAVEPOINT : l'échec de l'insertion ne déclenche pas
        # un rollback global de la session appelante.
        with db.begin_nested():
            db.add(entree)
            db.flush()

        return True

    except Exception:
        logger.exception(
            "Échec de journalisation SA-63 (événement=%s, trace_id=%s).",
            evenement,
            trace_id,
        )
        return False
