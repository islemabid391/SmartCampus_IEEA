"""Service de préinscription : brouillon, modification, soumission (SA-74).

Une préinscription = un candidat + une formation (unique). Elle naît en « brouillon » (ici ou via le
chat, SA-63), reste modifiable, puis est « soumise » une fois les champs obligatoires remplis et le
consentement donné. Une demande soumise n'est plus modifiable par le candidat.
"""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.models.catalogue import Formation
from app.models.utilisateur import Preinscription, Utilisateur
from app.schemas.preinscription import InformationsCandidat, PreinscriptionResponse
from app.services.audit_service import journaliser
from app.services.preinscription_confirmation_service import PreinscriptionErreur

CHAMPS_OBLIGATOIRES = (
    "telephone", "date_naissance", "nationalite", "niveau_etudes",
    "diplome_obtenu", "etablissement_origine", "annee_obtention", "moyenne",
)


class ChampsManquantsErreur(PreinscriptionErreur):
    def __init__(self, champs: list[str]):
        self.champs = champs
        super().__init__("Champs obligatoires manquants : " + ", ".join(champs), 422)


def champs_manquants(p: Preinscription) -> list[str]:
    return [c for c in CHAMPS_OBLIGATOIRES if getattr(p, c) in (None, "")]


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _verifier_candidat(u: Utilisateur | None) -> None:
    if u is None or not u.actif or u.role != Role.CANDIDAT:
        raise PreinscriptionErreur("Un compte candidat actif est nécessaire.", 403)


def _charger(db: Session, utilisateur: Utilisateur, preinscription_id: int, verrou: bool = False) -> Preinscription:
    requete = select(Preinscription).where(
        Preinscription.id == preinscription_id, Preinscription.utilisateur_id == utilisateur.id)
    if verrou:
        requete = requete.with_for_update()
    p = db.scalar(requete)
    if p is None:                          # inexistante ou appartenant à quelqu'un d'autre : même réponse
        raise PreinscriptionErreur("Préinscription introuvable.", 404)
    return p


def _brouillon_modifiable(p: Preinscription) -> None:
    if p.statut != "brouillon":
        raise PreinscriptionErreur(
            f"Cette préinscription est « {p.statut} » : elle n'est plus modifiable.", 409)


def vue(db: Session, p: Preinscription) -> PreinscriptionResponse:
    formation = db.get(Formation, p.formation_id)
    reponse = PreinscriptionResponse.model_validate(p)
    reponse.formation_nom = formation.nom if formation else None
    reponse.champs_manquants = champs_manquants(p) if p.statut == "brouillon" else []
    return reponse


def _journal(db: Session, utilisateur: Utilisateur, evenement: str, p: Preinscription) -> None:
    journaliser(db, trace_id=uuid4().hex, evenement=evenement, statut="ok",
                utilisateur_id=utilisateur.id, details={"preinscription_id": p.id, "formation_id": p.formation_id})


def creer_brouillon(db: Session, utilisateur: Utilisateur, formation_id: int,
                    infos: InformationsCandidat) -> Preinscription:
    _verifier_candidat(utilisateur)
    formation = db.get(Formation, formation_id)
    if formation is None:
        raise PreinscriptionErreur("Formation introuvable.", 404)
    if formation.statut_publication != "publie":
        raise PreinscriptionErreur("Cette formation n'est pas actuellement publiée.", 409)
    existante = db.scalar(select(Preinscription).where(
        Preinscription.utilisateur_id == utilisateur.id, Preinscription.formation_id == formation_id))
    if existante is not None:
        raise PreinscriptionErreur(
            f"Vous avez déjà une préinscription pour cette formation (id {existante.id}, "
            f"statut « {existante.statut} »).", 409)

    valeurs = infos.model_dump(exclude_unset=True)
    valeurs.setdefault("telephone", utilisateur.telephone)       # repris du profil s'il n'est pas fourni
    p = Preinscription(utilisateur_id=utilisateur.id, formation_id=formation_id, statut="brouillon", **valeurs)
    try:
        with db.begin_nested():
            db.add(p)
            db.flush()
    except IntegrityError:                  # deux créations simultanées : l'une des deux perd
        raise PreinscriptionErreur("Vous avez déjà une préinscription pour cette formation.", 409)
    _journal(db, utilisateur, "preinscription_brouillon_cree", p)
    db.commit()
    db.refresh(p)
    return p


def modifier_brouillon(db: Session, utilisateur: Utilisateur, preinscription_id: int,
                       infos: InformationsCandidat) -> Preinscription:
    _verifier_candidat(utilisateur)
    p = _charger(db, utilisateur, preinscription_id, verrou=True)
    _brouillon_modifiable(p)
    for champ, valeur in infos.model_dump(exclude_unset=True).items():
        setattr(p, champ, valeur)
    p.date_modification = _maintenant()
    db.commit()
    db.refresh(p)
    return p


def soumettre(db: Session, utilisateur: Utilisateur, preinscription_id: int, consentement: bool) -> Preinscription:
    _verifier_candidat(utilisateur)
    if consentement is not True:
        raise PreinscriptionErreur("Le consentement explicite est obligatoire.", 400)
    p = _charger(db, utilisateur, preinscription_id, verrou=True)
    _brouillon_modifiable(p)
    manquants = champs_manquants(p)
    if manquants:
        raise ChampsManquantsErreur(manquants)
    formation = db.get(Formation, p.formation_id)
    if formation is None or formation.statut_publication != "publie":
        raise PreinscriptionErreur("Cette formation n'est plus ouverte aux préinscriptions.", 409)
    p.statut, p.consentement = "soumise", True
    p.date_soumission = p.date_modification = _maintenant()
    _journal(db, utilisateur, "preinscription_soumise", p)
    db.commit()
    db.refresh(p)
    return p


def supprimer_brouillon(db: Session, utilisateur: Utilisateur, preinscription_id: int) -> None:
    _verifier_candidat(utilisateur)
    p = _charger(db, utilisateur, preinscription_id, verrou=True)
    _brouillon_modifiable(p)
    db.delete(p)
    db.commit()


def obtenir(db: Session, utilisateur: Utilisateur, preinscription_id: int) -> Preinscription:
    _verifier_candidat(utilisateur)
    return _charger(db, utilisateur, preinscription_id)


def lister(db: Session, utilisateur: Utilisateur) -> list[Preinscription]:
    _verifier_candidat(utilisateur)
    return list(db.scalars(select(Preinscription).where(Preinscription.utilisateur_id == utilisateur.id)
                           .order_by(Preinscription.id.desc())).all())
