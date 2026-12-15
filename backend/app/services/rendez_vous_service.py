"""Service de gestion des rendez-vous (SA-75).

Le responsable d'un établissement publie des créneaux. Un candidat ayant soumis sa préinscription
réserve un créneau libre : le rendez-vous naît « propose », puis le responsable le « confirme ».
Un créneau déjà réservé est bloqué automatiquement : verrou de ligne pendant la réservation, et
index unique partiel en base comme garde-fou ultime (deux réservations simultanées : une seule gagne).
"""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.models.catalogue import Formation
from app.models.utilisateur import CreneauRendezVous, Preinscription, RendezVous, Utilisateur
from app.schemas.rendez_vous import CreneauCreate, CreneauResponse, RendezVousResponse
from app.services.audit_service import journaliser

STATUTS_ACTIFS = ("propose", "confirme", "realise")      # occupent un créneau
STATUTS_PREINSCRIPTION_OK = ("soumise", "en_cours")      # autorisent la prise de rendez-vous


class RendezVousErreur(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _verifier_role(u: Utilisateur | None, role: str) -> None:
    if u is None or not u.actif or u.role != role:
        raise RendezVousErreur("Accès refusé pour votre rôle.", 403)


def _journal(db: Session, user: Utilisateur, evenement: str, **details) -> None:
    journaliser(db, trace_id=uuid4().hex, evenement=evenement, statut="ok",
                utilisateur_id=user.id, details=details)


def _occupe():
    """Condition SQL : le créneau a un rendez-vous actif."""
    return exists().where(RendezVous.creneau_id == CreneauRendezVous.id,
                          RendezVous.statut.in_(STATUTS_ACTIFS))


# --------------------------------------------------------------------------- responsable : créneaux
def creer_creneau(db: Session, responsable: Utilisateur, data: CreneauCreate) -> CreneauRendezVous:
    _verifier_role(responsable, Role.RESPONSABLE)
    if data.debut <= _maintenant():
        raise RendezVousErreur("Le créneau doit commencer dans le futur.", 422)
    chevauche = db.scalar(select(CreneauRendezVous.id).where(
        CreneauRendezVous.responsable_id == responsable.id,
        CreneauRendezVous.debut < data.fin, CreneauRendezVous.fin > data.debut).limit(1))
    if chevauche is not None:
        raise RendezVousErreur("Ce créneau chevauche un de vos créneaux existants.", 409)
    c = CreneauRendezVous(responsable_id=responsable.id, debut=data.debut, fin=data.fin,
                          lieu_ou_lien=data.lieu_ou_lien)
    try:
        with db.begin_nested():
            db.add(c)
            db.flush()
    except IntegrityError:
        raise RendezVousErreur("Un créneau existe déjà à cette heure de début.", 409)
    _journal(db, responsable, "creneau_cree", creneau_id=c.id)
    db.commit()
    db.refresh(c)
    return c


def lister_creneaux_responsable(db: Session, responsable: Utilisateur,
                                a_venir: bool = True) -> list[CreneauResponse]:
    _verifier_role(responsable, Role.RESPONSABLE)
    requete = select(CreneauRendezVous, _occupe()).where(CreneauRendezVous.responsable_id == responsable.id)
    if a_venir:
        requete = requete.where(CreneauRendezVous.fin > _maintenant())
    lignes = db.execute(requete.order_by(CreneauRendezVous.debut)).all()
    return [_vue_creneau(c, reserve) for c, reserve in lignes]


def supprimer_creneau(db: Session, responsable: Utilisateur, creneau_id: int) -> None:
    _verifier_role(responsable, Role.RESPONSABLE)
    c = db.scalar(select(CreneauRendezVous).where(
        CreneauRendezVous.id == creneau_id, CreneauRendezVous.responsable_id == responsable.id).with_for_update())
    if c is None:
        raise RendezVousErreur("Créneau introuvable.", 404)
    if db.scalar(select(_occupe().where(CreneauRendezVous.id == c.id))):
        raise RendezVousErreur("Ce créneau est réservé : annulez d'abord le rendez-vous.", 409)
    db.delete(c)
    _journal(db, responsable, "creneau_supprime", creneau_id=creneau_id)
    db.commit()


def _vue_creneau(c: CreneauRendezVous, reserve: bool) -> CreneauResponse:
    r = CreneauResponse.model_validate(c)
    r.reserve = bool(reserve)
    return r


# --------------------------------------------------------------------------- candidat
def _preinscription(db: Session, candidat: Utilisateur, preinscription_id: int, verrou: bool = False) -> Preinscription:
    requete = select(Preinscription).where(
        Preinscription.id == preinscription_id, Preinscription.utilisateur_id == candidat.id)
    p = db.scalar(requete.with_for_update() if verrou else requete)
    if p is None:
        raise RendezVousErreur("Préinscription introuvable.", 404)
    return p


def _etablissement_de(db: Session, p: Preinscription) -> int | None:
    formation = db.get(Formation, p.formation_id)
    return formation.etablissement_id if formation else None


def creneaux_disponibles(db: Session, candidat: Utilisateur, preinscription_id: int,
                         du: datetime | None = None, au: datetime | None = None) -> list[CreneauResponse]:
    """Créneaux libres, à venir, des responsables de l'établissement de la formation choisie."""
    _verifier_role(candidat, Role.CANDIDAT)
    p = _preinscription(db, candidat, preinscription_id)
    requete = (select(CreneauRendezVous)
               .join(Utilisateur, Utilisateur.id == CreneauRendezVous.responsable_id)
               .where(Utilisateur.etablissement_id == _etablissement_de(db, p), Utilisateur.actif.is_(True),
                      CreneauRendezVous.debut > _maintenant(), ~_occupe()))
    if du is not None:
        requete = requete.where(CreneauRendezVous.debut >= du)
    if au is not None:
        requete = requete.where(CreneauRendezVous.debut <= au)
    return [_vue_creneau(c, False) for c in db.scalars(requete.order_by(CreneauRendezVous.debut)).all()]


def controler_reservation(db: Session, candidat: Utilisateur, preinscription_id: int, creneau_id: int,
                          verrou: bool = False) -> tuple[Preinscription, CreneauRendezVous]:
    """Vérifie qu'une réservation est possible (sans rien écrire). verrou=True : verrouille les lignes."""
    _verifier_role(candidat, Role.CANDIDAT)
    p = _preinscription(db, candidat, preinscription_id, verrou=verrou)
    if p.statut not in STATUTS_PREINSCRIPTION_OK:
        raise RendezVousErreur(
            "Soumettez d'abord votre préinscription avant de réserver un rendez-vous.", 409)
    deja = db.scalar(select(RendezVous.id).where(
        RendezVous.preinscription_id == p.id, RendezVous.statut.in_(("propose", "confirme"))).limit(1))
    if deja is not None:
        raise RendezVousErreur("Vous avez déjà un rendez-vous en cours pour cette préinscription.", 409)

    requete = select(CreneauRendezVous).where(CreneauRendezVous.id == creneau_id)
    c = db.scalar(requete.with_for_update() if verrou else requete)
    responsable = db.get(Utilisateur, c.responsable_id) if c else None
    if (c is None or responsable is None or not responsable.actif
            or responsable.etablissement_id != _etablissement_de(db, p)):
        raise RendezVousErreur("Créneau introuvable pour cette formation.", 404)
    if c.debut <= _maintenant():
        raise RendezVousErreur("Ce créneau est déjà passé.", 409)
    if db.scalar(select(_occupe().where(CreneauRendezVous.id == c.id))):
        raise RendezVousErreur("Ce créneau vient d'être réservé : choisissez-en un autre.", 409)
    return p, c


def reserver(db: Session, candidat: Utilisateur, preinscription_id: int, creneau_id: int) -> RendezVous:
    p, c = controler_reservation(db, candidat, preinscription_id, creneau_id, verrou=True)
    rdv = RendezVous(preinscription_id=p.id, responsable_id=c.responsable_id, creneau_id=c.id,
                     date_heure=c.debut, statut="propose", lieu_ou_lien=c.lieu_ou_lien)
    try:
        with db.begin_nested():
            db.add(rdv)
            db.flush()
    except IntegrityError:                  # garde-fou : index unique partiel
        raise RendezVousErreur("Ce créneau vient d'être réservé : choisissez-en un autre.", 409)
    _journal(db, candidat, "rendez_vous_reserve", rendez_vous_id=rdv.id, creneau_id=c.id, preinscription_id=p.id)
    db.commit()
    db.refresh(rdv)
    return rdv


def lister_candidat(db: Session, candidat: Utilisateur) -> list[RendezVous]:
    _verifier_role(candidat, Role.CANDIDAT)
    return list(db.scalars(
        select(RendezVous).join(Preinscription, Preinscription.id == RendezVous.preinscription_id)
        .where(Preinscription.utilisateur_id == candidat.id).order_by(RendezVous.date_heure)).all())


# --------------------------------------------------------------------------- responsable : rendez-vous
def lister_responsable(db: Session, responsable: Utilisateur, statut: str | None = None) -> list[RendezVous]:
    _verifier_role(responsable, Role.RESPONSABLE)
    requete = select(RendezVous).where(RendezVous.responsable_id == responsable.id)
    if statut:
        requete = requete.where(RendezVous.statut == statut)
    return list(db.scalars(requete.order_by(RendezVous.date_heure)).all())


def confirmer(db: Session, responsable: Utilisateur, rendez_vous_id: int) -> RendezVous:
    _verifier_role(responsable, Role.RESPONSABLE)
    rdv = db.scalar(select(RendezVous).where(
        RendezVous.id == rendez_vous_id, RendezVous.responsable_id == responsable.id).with_for_update())
    if rdv is None:
        raise RendezVousErreur("Rendez-vous introuvable.", 404)
    if rdv.statut != "propose":
        raise RendezVousErreur(f"Ce rendez-vous est « {rdv.statut} » : il ne peut pas être confirmé.", 409)
    if rdv.date_heure <= _maintenant():
        raise RendezVousErreur("Ce rendez-vous est déjà passé.", 409)
    rdv.statut, rdv.date_modification = "confirme", _maintenant()
    _journal(db, responsable, "rendez_vous_confirme", rendez_vous_id=rdv.id)
    db.commit()
    db.refresh(rdv)
    return rdv


def annuler(db: Session, utilisateur: Utilisateur, rendez_vous_id: int) -> RendezVous:
    """Annulation par le candidat concerné ou par le responsable du rendez-vous ; le créneau redevient libre."""
    if utilisateur is None or not utilisateur.actif or utilisateur.role not in (Role.CANDIDAT, Role.RESPONSABLE):
        raise RendezVousErreur("Accès refusé pour votre rôle.", 403)
    requete = select(RendezVous).where(RendezVous.id == rendez_vous_id)
    if utilisateur.role == Role.RESPONSABLE:
        requete = requete.where(RendezVous.responsable_id == utilisateur.id)
    else:
        requete = requete.join(Preinscription, Preinscription.id == RendezVous.preinscription_id).where(
            Preinscription.utilisateur_id == utilisateur.id)
    rdv = db.scalar(requete.with_for_update(of=RendezVous))
    if rdv is None:
        raise RendezVousErreur("Rendez-vous introuvable.", 404)
    if rdv.statut not in ("propose", "confirme"):
        raise RendezVousErreur(f"Ce rendez-vous est « {rdv.statut} » : il ne peut pas être annulé.", 409)
    rdv.statut, rdv.date_modification = "annule", _maintenant()
    _journal(db, utilisateur, "rendez_vous_annule", rendez_vous_id=rdv.id, par=utilisateur.role)
    db.commit()
    db.refresh(rdv)
    return rdv


# --------------------------------------------------------------------------- présentation
def vue(db: Session, rdv: RendezVous) -> RendezVousResponse:
    r = RendezVousResponse.model_validate(rdv)
    creneau = db.get(CreneauRendezVous, rdv.creneau_id) if rdv.creneau_id else None
    r.fin = creneau.fin if creneau else None
    resp = db.get(Utilisateur, rdv.responsable_id)
    r.responsable_nom = f"{resp.prenom} {resp.nom}" if resp else None
    p = db.get(Preinscription, rdv.preinscription_id)
    if p is not None:
        cand = db.get(Utilisateur, p.utilisateur_id)
        r.candidat_nom = f"{cand.prenom} {cand.nom}" if cand else None
        formation = db.get(Formation, p.formation_id)
        r.formation_nom = formation.nom if formation else None
    return r
