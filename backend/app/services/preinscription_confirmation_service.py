
"""Confirmation sécurisée et gestion du cycle de vie des préinscriptions (SA-63)."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.models.catalogue import Formation
from app.models.confirmation_preinscription import ConfirmationPreinscription
from app.models.utilisateur import Conversation, Preinscription, Utilisateur


DUREE_CONFIRMATION_MINUTES = 10
MAX_DEMANDES_PAR_HEURE = 5
DELAI_PURGE_JOURS = 30
TAILLE_LOT_PURGE = 500

STATUT_FORMATION_PUBLIEE = "publie"


class PreinscriptionErreur(Exception):
    """Erreur métier liée au processus de préinscription."""

    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _normaliser_datetime(valeur: datetime) -> datetime:
    """Normalise les dates éventuellement naïves renvoyées par SQLite."""
    if valeur.tzinfo is None:
        return valeur.replace(tzinfo=timezone.utc)
    return valeur.astimezone(timezone.utc)


def _est_expiree(date_expiration: datetime, maintenant: datetime) -> bool:
    return _normaliser_datetime(date_expiration) <= maintenant


def _verifier_candidat(utilisateur: Utilisateur | None) -> None:
    if (
        utilisateur is None
        or not utilisateur.actif
        or utilisateur.role != Role.CANDIDAT
    ):
        raise PreinscriptionErreur(
            "Un compte candidat actif est nécessaire.",
            403,
        )


def _verrouiller_candidat(
    db: Session,
    utilisateur: Utilisateur,
) -> Utilisateur:
    """Verrouille le compte pour sérialiser ses opérations sensibles."""
    candidat = db.scalar(
        select(Utilisateur)
        .where(Utilisateur.id == utilisateur.id)
        .with_for_update()
    )

    _verifier_candidat(candidat)
    return candidat


def _verifier_conversation(
    db: Session,
    utilisateur_id: int,
    conversation_id: int,
) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.utilisateur_id == utilisateur_id,
        )
    )

    if conversation is None:
        raise PreinscriptionErreur(
            "Conversation introuvable ou non autorisée.",
            404,
        )

    return conversation


def _verifier_formation(
    db: Session,
    formation_id: int,
) -> Formation:
    formation = db.get(Formation, formation_id)

    if formation is None:
        raise PreinscriptionErreur(
            "Formation introuvable.",
            404,
        )

    if formation.statut_publication != STATUT_FORMATION_PUBLIEE:
        raise PreinscriptionErreur(
            "Cette formation n'est pas actuellement publiée.",
            409,
        )

    return formation


def _reponse_brouillon(preinscription: Preinscription) -> dict:
    """Construit la réponse stable d'une confirmation réussie."""
    return {
        "preinscription_id": preinscription.id,
        "formation_id": preinscription.formation_id,
        "statut": preinscription.statut,
        "message": (
            "Votre préinscription a été créée en brouillon. "
            "Elle n'a pas encore été soumise officiellement."
        ),
    }


def demander_confirmation(
    db: Session,
    utilisateur: Utilisateur,
    conversation_id: int,
    formation_id: int,
) -> dict:
    """Crée une confirmation temporaire sans créer de préinscription."""
    utilisateur = _verrouiller_candidat(db, utilisateur)
    maintenant = _maintenant()

    _verifier_conversation(
        db,
        utilisateur.id,
        conversation_id,
    )

    formation = _verifier_formation(db, formation_id)

    existante = db.scalar(
        select(Preinscription).where(
            Preinscription.utilisateur_id == utilisateur.id,
            Preinscription.formation_id == formation.id,
        )
    )

    if existante is not None:
        raise PreinscriptionErreur(
            "Une préinscription existe déjà pour cette formation.",
            409,
        )

    demandes_recentes = db.scalar(
        select(func.count())
        .select_from(ConfirmationPreinscription)
        .where(
            ConfirmationPreinscription.utilisateur_id == utilisateur.id,
            ConfirmationPreinscription.date_creation
            >= maintenant - timedelta(hours=1),
        )
    ) or 0

    if demandes_recentes >= MAX_DEMANDES_PAR_HEURE:
        raise PreinscriptionErreur(
            "Trop de demandes. Réessayez plus tard.",
            429,
        )

    demande_en_cours = db.scalar(
        select(ConfirmationPreinscription).where(
            ConfirmationPreinscription.utilisateur_id == utilisateur.id,
            ConfirmationPreinscription.formation_id == formation.id,
            ConfirmationPreinscription.date_consommation.is_(None),
            ConfirmationPreinscription.date_annulation.is_(None),
            ConfirmationPreinscription.date_expiration > maintenant,
        )
    )

    if demande_en_cours is not None:
        raise PreinscriptionErreur(
            "Une demande de confirmation est déjà en attente pour cette formation.",
            409,
        )

    token = token_urlsafe(32)

    demande = ConfirmationPreinscription(
        token_hash=sha256(token.encode("utf-8")).hexdigest(),
        utilisateur_id=utilisateur.id,
        conversation_id=conversation_id,
        formation_id=formation.id,
        date_expiration=maintenant
        + timedelta(minutes=DUREE_CONFIRMATION_MINUTES),
    )

    try:
        db.add(demande)
        db.commit()
        db.refresh(demande)
    except IntegrityError:
        db.rollback()
        raise PreinscriptionErreur(
            "Impossible de créer la demande de confirmation.",
            409,
        )
    except Exception:
        db.rollback()
        raise

    return {
        "confirmation_id": demande.id,
        "token": token,
        "formation": formation.nom,
        "statut": "confirmation_requise",
        "expiration": demande.date_expiration.isoformat(),
        "message": (
            f"Confirmez-vous votre demande de préinscription "
            f"à la formation {formation.nom} ? "
            "Aucune préinscription ne sera créée sans votre confirmation."
        ),
    }


def confirmer_preinscription(
    db: Session,
    utilisateur: Utilisateur,
    conversation_id: int,
    token: str,
    consentement: bool,
) -> dict:
    """Consomme un jeton et crée un brouillon de façon idempotente."""
    utilisateur = _verrouiller_candidat(db, utilisateur)

    if consentement is not True:
        raise PreinscriptionErreur(
            "Le consentement explicite est obligatoire.",
            400,
        )

    if not token or len(token) > 256:
        raise PreinscriptionErreur("Jeton invalide.", 400)

    _verifier_conversation(
        db,
        utilisateur.id,
        conversation_id,
    )

    empreinte = sha256(token.encode("utf-8")).hexdigest()
    maintenant = _maintenant()

    try:
        demande = db.scalar(
            select(ConfirmationPreinscription)
            .where(
                ConfirmationPreinscription.token_hash == empreinte,
                ConfirmationPreinscription.utilisateur_id == utilisateur.id,
                ConfirmationPreinscription.conversation_id == conversation_id,
            )
            .with_for_update()
        )

        if demande is None:
            raise PreinscriptionErreur(
                "Confirmation inconnue ou non autorisée.",
                404,
            )

        # Une annulation ne peut jamais être transformée en confirmation.
        if demande.date_annulation is not None:
            raise PreinscriptionErreur(
                "Cette demande de confirmation a été annulée.",
                409,
            )

        # Idempotence : retourner le brouillon déjà créé.
        # Cette vérification doit précéder celle de l'expiration.
        if demande.date_consommation is not None:
            if demande.preinscription_id is None:
                raise PreinscriptionErreur(
                    "Cette confirmation a déjà été utilisée, "
                    "mais son brouillon n'est plus disponible.",
                    409,
                )

            preinscription = db.get(
                Preinscription,
                demande.preinscription_id,
            )

            if preinscription is None:
                raise PreinscriptionErreur(
                    "Le brouillon associé à cette confirmation "
                    "n'est plus disponible.",
                    409,
                )

            return _reponse_brouillon(preinscription)

        if _est_expiree(demande.date_expiration, maintenant):
            raise PreinscriptionErreur(
                "La confirmation a expiré. Veuillez refaire votre demande.",
                410,
            )

        # Vérifier à nouveau la disponibilité de la formation.
        _verifier_formation(db, demande.formation_id)

        existante = db.scalar(
            select(Preinscription).where(
                Preinscription.utilisateur_id == utilisateur.id,
                Preinscription.formation_id == demande.formation_id,
            )
        )

        if existante is not None:
            raise PreinscriptionErreur(
                "Une préinscription existe déjà pour cette formation.",
                409,
            )

        preinscription = Preinscription(
            utilisateur_id=utilisateur.id,
            formation_id=demande.formation_id,
            statut="brouillon",
            consentement=True,
        )

        db.add(preinscription)
        db.flush()

        # Enregistrer le lien avant le commit : la création du brouillon
        # et la consommation du jeton sont dans la même transaction.
        demande.preinscription_id = preinscription.id
        demande.date_consommation = maintenant

        db.commit()
        db.refresh(preinscription)

        return _reponse_brouillon(preinscription)

    except PreinscriptionErreur:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise PreinscriptionErreur(
            "Une préinscription existe déjà ou une opération concurrente "
            "a été détectée.",
            409,
        )

    except Exception:
        db.rollback()
        raise


def annuler_confirmation(
    db: Session,
    utilisateur: Utilisateur,
    conversation_id: int,
    token: str,
) -> dict:
    """Annule une confirmation encore en attente."""
    utilisateur = _verrouiller_candidat(db, utilisateur)

    if not token or len(token) > 256:
        raise PreinscriptionErreur("Jeton invalide.", 400)

    _verifier_conversation(
        db,
        utilisateur.id,
        conversation_id,
    )

    empreinte = sha256(token.encode("utf-8")).hexdigest()

    try:
        demande = db.scalar(
            select(ConfirmationPreinscription)
            .where(
                ConfirmationPreinscription.token_hash == empreinte,
                ConfirmationPreinscription.utilisateur_id == utilisateur.id,
                ConfirmationPreinscription.conversation_id == conversation_id,
            )
            .with_for_update()
        )

        if demande is None:
            raise PreinscriptionErreur(
                "Confirmation inconnue ou non autorisée.",
                404,
            )

        if demande.date_consommation is not None:
            raise PreinscriptionErreur(
                "Cette confirmation a déjà été utilisée et ne peut plus être annulée.",
                409,
            )

        if demande.date_annulation is not None:
            return {
                "confirmation_id": demande.id,
                "statut": "annulee",
                "message": "Cette demande a déjà été annulée.",
            }

        if _est_expiree(demande.date_expiration, _maintenant()):
            raise PreinscriptionErreur(
                "Cette confirmation a expiré et ne peut plus être annulée.",
                410,
            )

        demande.date_annulation = _maintenant()
        db.commit()

        return {
            "confirmation_id": demande.id,
            "statut": "annulee",
            "message": "La demande de confirmation a été annulée.",
        }

    except PreinscriptionErreur:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


def purger_confirmations_expirees(
    db: Session,
    delai_jours: int = DELAI_PURGE_JOURS,
    limite: int = TAILLE_LOT_PURGE,
) -> int:
    """
    Supprime un lot de confirmations expirées depuis un délai de rétention.

    Les confirmations consommées ou annulées sont également conservées
    pendant cette période, puis supprimées.
    """
    if delai_jours < 1:
        raise ValueError("delai_jours doit être supérieur ou égal à 1.")

    if limite < 1:
        raise ValueError("limite doit être supérieur ou égal à 1.")

    date_limite = _maintenant() - timedelta(days=delai_jours)

    identifiants = (
        select(ConfirmationPreinscription.id)
        .where(ConfirmationPreinscription.date_expiration < date_limite)
        .order_by(ConfirmationPreinscription.date_expiration.asc())
        .limit(limite)
    )

    try:
        resultat = db.execute(
            delete(ConfirmationPreinscription)
            .where(ConfirmationPreinscription.id.in_(identifiants))
            .execution_options(synchronize_session=False)
        )

        db.commit()
        return resultat.rowcount or 0

    except Exception:
        db.rollback()
        raise
