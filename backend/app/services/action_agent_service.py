"""Démarches accompagnées par l'agent : préinscription et rendez-vous (SA-76).

Cycle strict « préparer → récapitulatif → confirmer » :

1. PRÉPARER : l'agent (via un outil) alimente une action en attente (`ActionAgent`). Les
   informations sont validées une à une ; tant qu'il en manque, l'action reste en « collecte » et
   le service indique LA prochaine question. Rien n'est écrit dans le dossier du candidat.
2. RÉCAPITULER : quand tout est présent, l'action passe en « a_confirmer » (10 minutes) avec un
   récapitulatif lisible.
3. CONFIRMER : seul le candidat, via l'API authentifiée et avec son consentement explicite,
   déclenche l'écriture réelle en réutilisant les services SA-74 (préinscription) et SA-75
   (rendez-vous). L'agent n'a aucun moyen d'exécuter l'action lui-même.

Les identifiants (candidat, conversation) viennent toujours du contexte authentifié.
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.models.action_agent import STATUTS_ACTIFS, ActionAgent
from app.models.catalogue import Formation
from app.models.utilisateur import Conversation, CreneauRendezVous, Preinscription, RendezVous, Utilisateur
from app.schemas.preinscription import InformationsCandidat
from app.services import preinscription_service, rendez_vous_service
from app.services.audit_service import journaliser
from app.services.preinscription_confirmation_service import PreinscriptionErreur
from app.services.rendez_vous_service import RendezVousErreur

TYPE_PREINSCRIPTION = "preinscription"
TYPE_RENDEZ_VOUS = "rendez_vous"
DUREE_COLLECTE = timedelta(minutes=60)
DUREE_CONFIRMATION = timedelta(minutes=10)
MAX_PROPOSITIONS = 5

LIBELLES = {
    "telephone": "numéro de téléphone", "date_naissance": "date de naissance", "nationalite": "nationalité",
    "ville": "ville", "niveau_etudes": "niveau d'études", "diplome_obtenu": "diplôme obtenu",
    "etablissement_origine": "établissement d'origine", "annee_obtention": "année d'obtention",
    "moyenne": "moyenne", "motivation": "motivation",
}
QUESTIONS = {
    "telephone": "Quel est votre numéro de téléphone ?",
    "date_naissance": "Quelle est votre date de naissance (jour, mois, année) ?",
    "nationalite": "Quelle est votre nationalité ?",
    "niveau_etudes": "Quel est votre niveau d'études actuel (bac, bac+1, bac+2, licence, master ou autre) ?",
    "diplome_obtenu": "Quel diplôme avez-vous obtenu ou préparez-vous ?",
    "etablissement_origine": "Dans quel établissement avez-vous obtenu ce diplôme ?",
    "annee_obtention": "En quelle année l'avez-vous obtenu ?",
    "moyenne": "Quelle était votre moyenne (sur 20) ?",
}


class ActionErreur(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _candidat(utilisateur: Utilisateur | None) -> Utilisateur:
    if utilisateur is None or not utilisateur.actif or utilisateur.role != Role.CANDIDAT:
        raise ActionErreur("Un compte candidat actif est nécessaire.", 403)
    return utilisateur


def _conversation(db: Session, utilisateur: Utilisateur, conversation_id: int) -> Conversation:
    c = db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.utilisateur_id == utilisateur.id))
    if c is None:
        raise ActionErreur("Conversation introuvable ou non autorisée.", 404)
    return c


def _journal(db: Session, utilisateur: Utilisateur, evenement: str, statut: str, action: ActionAgent) -> None:
    journaliser(db, trace_id=uuid4().hex, evenement=evenement, statut=statut, utilisateur_id=utilisateur.id,
                conversation_id=action.conversation_id,
                details={"action_id": action.id, "type_action": action.type_action})


def _expiree(a: ActionAgent) -> bool:
    return a.date_expiration <= _maintenant()


def _active(db: Session, utilisateur: Utilisateur, conversation_id: int, type_action: str) -> ActionAgent | None:
    """Action active du candidat ; une action expirée est marquée comme telle et ignorée."""
    a = db.scalar(select(ActionAgent).where(
        ActionAgent.utilisateur_id == utilisateur.id, ActionAgent.conversation_id == conversation_id,
        ActionAgent.type_action == type_action, ActionAgent.statut.in_(STATUTS_ACTIFS)).with_for_update())
    if a is not None and a.statut != "en_execution" and _expiree(a):
        a.statut, a.date_modification = "expiree", _maintenant()
        db.flush()
        return None
    return a


def _nouvelle(db: Session, utilisateur: Utilisateur, conversation_id: int, type_action: str,
              payload: dict) -> ActionAgent:
    a = ActionAgent(utilisateur_id=utilisateur.id, conversation_id=conversation_id, type_action=type_action,
                    statut="collecte", payload=payload, date_expiration=_maintenant() + DUREE_COLLECTE)
    db.add(a)
    db.flush()
    return a


def _enregistrer(db: Session, a: ActionAgent, payload: dict, statut: str) -> None:
    a.payload = payload                      # JSONB : réaffectation pour que la modification soit détectée
    a.statut = statut
    a.date_modification = _maintenant()
    a.date_expiration = a.date_modification + (DUREE_CONFIRMATION if statut == "a_confirmer" else DUREE_COLLECTE)
    db.flush()


def action_a_confirmer(db: Session, utilisateur_id: int, conversation_id: int) -> ActionAgent | None:
    """Action dont le récapitulatif attend la confirmation du candidat (pour l'afficher dans le chat)."""
    a = db.scalar(select(ActionAgent).where(
        ActionAgent.utilisateur_id == utilisateur_id, ActionAgent.conversation_id == conversation_id,
        ActionAgent.statut == "a_confirmer").order_by(ActionAgent.id.desc()).limit(1))
    return a if a is not None and not _expiree(a) else None


def demarche_en_cours(db: Session, utilisateur_id: int, conversation_id: int) -> str | None:
    """Type de la démarche en cours (collecte ou récapitulatif), pour router la conversation."""
    a = db.scalar(select(ActionAgent).where(
        ActionAgent.utilisateur_id == utilisateur_id, ActionAgent.conversation_id == conversation_id,
        ActionAgent.statut.in_(("collecte", "a_confirmer")),
        ActionAgent.date_expiration > _maintenant()).order_by(ActionAgent.id.desc()).limit(1))
    return a.type_action if a is not None else None


# ----------------------------------------------------------------------------- préinscription
def _valider_infos(infos: dict) -> tuple[dict, list[str]]:
    """Valide champ par champ : les valeurs correctes sont retenues, les autres signalées."""
    valides, invalides = {}, []
    for champ, valeur in infos.items():
        if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
            continue
        try:
            modele = InformationsCandidat(**{champ: valeur})
        except (ValidationError, TypeError):
            invalides.append(champ)
            continue
        brut = modele.model_dump(mode="json", exclude_unset=True)
        if brut.get(champ) is not None:
            valides[champ] = brut[champ]
    return valides, invalides


def _manquants(payload: dict) -> list[str]:
    return [c for c in preinscription_service.CHAMPS_OBLIGATOIRES if payload.get(c) in (None, "")]


def _recap_preinscription(db: Session, payload: dict) -> list[dict]:
    formation = db.get(Formation, payload["formation_id"])
    lignes = [{"libelle": "Formation", "valeur": formation.nom if formation else "?"}]
    for champ in (*preinscription_service.CHAMPS_OBLIGATOIRES, "ville", "motivation"):
        if payload.get(champ) not in (None, ""):
            lignes.append({"libelle": LIBELLES[champ].capitalize(), "valeur": str(payload[champ])})
    return lignes


def preparer_preinscription(db: Session, utilisateur: Utilisateur, conversation_id: int,
                            formation_id: int | None, infos: dict) -> dict:
    """Collecte progressivement les informations d'une préinscription (aucune écriture au dossier)."""
    _candidat(utilisateur)
    _conversation(db, utilisateur, conversation_id)
    a = _active(db, utilisateur, conversation_id, TYPE_PREINSCRIPTION)

    if a is None and formation_id is None:
        raise ActionErreur("Précisez d'abord la formation visée.", 422)
    payload = dict(a.payload) if a is not None else {}
    if formation_id is not None and formation_id != payload.get("formation_id"):
        formation = db.get(Formation, formation_id)
        if formation is None:
            raise ActionErreur("Formation introuvable.", 404)
        if formation.statut_publication != "publie":
            raise ActionErreur("Cette formation n'est pas actuellement publiée.", 409)
        existante = db.scalar(select(Preinscription).where(
            Preinscription.utilisateur_id == utilisateur.id, Preinscription.formation_id == formation_id))
        if existante is not None and existante.statut != "brouillon":
            raise ActionErreur(
                f"Vous avez déjà une préinscription « {existante.statut} » pour cette formation.", 409)
        payload["formation_id"] = formation_id
        # reprise de ce qui est déjà connu : brouillon existant, puis téléphone du profil
        if existante is not None:
            connu = InformationsCandidat.model_validate(existante, from_attributes=True)
            for champ, valeur in connu.model_dump(mode="json", exclude_none=True).items():
                payload.setdefault(champ, valeur)
        if utilisateur.telephone:
            payload.setdefault("telephone", utilisateur.telephone)

    valides, invalides = _valider_infos(infos or {})
    payload.update(valides)
    manquants = _manquants(payload)

    if a is None:
        a = _nouvelle(db, utilisateur, conversation_id, TYPE_PREINSCRIPTION, payload)
    statut = "collecte" if manquants else "a_confirmer"
    _enregistrer(db, a, payload, statut)
    _journal(db, utilisateur, "action_preparee", statut, a)
    db.commit()

    formation = db.get(Formation, payload["formation_id"])
    retour = {
        "action_id": a.id, "type_action": TYPE_PREINSCRIPTION, "statut": statut,
        "formation": formation.nom if formation else None,
        "informations_retenues": {LIBELLES[c]: v for c, v in payload.items() if c in LIBELLES},
        "informations_invalides": [LIBELLES[c] for c in invalides],
    }
    if manquants:
        retour["informations_manquantes"] = [LIBELLES[c] for c in manquants]
        retour["question_a_poser"] = QUESTIONS[manquants[0]]
    else:
        retour["recapitulatif"] = _recap_preinscription(db, payload)
        retour["expire_le"] = a.date_expiration.isoformat()
    return retour


# ----------------------------------------------------------------------------- rendez-vous
def _fiche_creneau(c: CreneauRendezVous) -> dict:
    return {"debut": c.debut.isoformat(), "fin": c.fin.isoformat(), "lieu_ou_lien": c.lieu_ou_lien}


def preparer_rendez_vous(db: Session, utilisateur: Utilisateur, conversation_id: int,
                         preinscription_id: int | None, numero_creneau: int | None) -> dict:
    """Propose des créneaux libres, puis prépare la réservation du créneau choisi (par son numéro)."""
    _candidat(utilisateur)
    _conversation(db, utilisateur, conversation_id)
    a = _active(db, utilisateur, conversation_id, TYPE_RENDEZ_VOUS)
    payload = dict(a.payload) if a is not None else {}

    if preinscription_id is None:
        preinscription_id = payload.get("preinscription_id")
    if preinscription_id is None:
        eligibles = db.scalars(select(Preinscription).where(
            Preinscription.utilisateur_id == utilisateur.id,
            Preinscription.statut.in_(rendez_vous_service.STATUTS_PREINSCRIPTION_OK))
            .order_by(Preinscription.id)).all()
        if not eligibles:
            raise ActionErreur("Soumettez d'abord votre préinscription avant de réserver un rendez-vous.", 409)
        if len(eligibles) > 1:
            raise ActionErreur(
                "Plusieurs préinscriptions : précisez la formation concernée ("
                + ", ".join(db.get(Formation, p.formation_id).nom for p in eligibles) + ").", 422)
        preinscription_id = eligibles[0].id

    payload["preinscription_id"] = preinscription_id
    propositions: list[int] = payload.get("propositions") or []

    choisi: int | None = None
    if numero_creneau is not None:
        if not 1 <= numero_creneau <= len(propositions):
            raise ActionErreur("Choisissez un des numéros de créneaux proposés.", 422)
        choisi = propositions[numero_creneau - 1]

    if choisi is None:
        libres = rendez_vous_service.creneaux_disponibles(db, utilisateur, preinscription_id)[:MAX_PROPOSITIONS]
        if not libres:
            raise ActionErreur("Aucun créneau n'est disponible pour le moment.", 404)
        payload["propositions"] = [c.id for c in libres]
        payload.pop("creneau_id", None)
        a = a or _nouvelle(db, utilisateur, conversation_id, TYPE_RENDEZ_VOUS, payload)
        _enregistrer(db, a, payload, "collecte")
        _journal(db, utilisateur, "action_preparee", "collecte", a)
        db.commit()
        return {
            "action_id": a.id, "type_action": TYPE_RENDEZ_VOUS, "statut": "collecte",
            "creneaux_proposes": [{"numero": i, **_fiche_creneau(c)} for i, c in enumerate(libres, 1)],
            "question_a_poser": "Quel créneau choisissez-vous ? (donnez son numéro)",
        }

    try:
        _, c = rendez_vous_service.controler_reservation(db, utilisateur, preinscription_id, choisi)
    except RendezVousErreur as e:
        raise ActionErreur(e.message, e.status_code) from e
    payload["creneau_id"] = choisi
    a = a or _nouvelle(db, utilisateur, conversation_id, TYPE_RENDEZ_VOUS, payload)
    _enregistrer(db, a, payload, "a_confirmer")
    _journal(db, utilisateur, "action_preparee", "a_confirmer", a)
    db.commit()
    p = db.get(Preinscription, preinscription_id)
    formation = db.get(Formation, p.formation_id)
    return {
        "action_id": a.id, "type_action": TYPE_RENDEZ_VOUS, "statut": "a_confirmer",
        "recapitulatif": [
            {"libelle": "Formation", "valeur": formation.nom if formation else "?"},
            {"libelle": "Début", "valeur": c.debut.isoformat()},
            {"libelle": "Fin", "valeur": c.fin.isoformat()},
            {"libelle": "Lieu ou lien", "valeur": c.lieu_ou_lien or "à communiquer"},
        ],
        "expire_le": a.date_expiration.isoformat(),
    }


# ----------------------------------------------------------------------------- confirmation
def _charger(db: Session, utilisateur: Utilisateur, action_id: int) -> ActionAgent:
    a = db.scalar(select(ActionAgent).where(
        ActionAgent.id == action_id, ActionAgent.utilisateur_id == utilisateur.id).with_for_update())
    if a is None:
        raise ActionErreur("Action introuvable.", 404)
    return a


def lire(db: Session, utilisateur: Utilisateur, action_id: int) -> dict:
    _candidat(utilisateur)
    a = _charger(db, utilisateur, action_id)
    if a.statut in ("collecte", "a_confirmer") and _expiree(a):
        a.statut, a.date_modification = "expiree", _maintenant()
        db.commit()
    vue = {"action_id": a.id, "type_action": a.type_action, "statut": a.statut,
           "expire_le": a.date_expiration.isoformat(), "resultat": a.resultat}
    if a.statut == "a_confirmer":
        vue["recapitulatif"] = (_recap_preinscription(db, a.payload) if a.type_action == TYPE_PREINSCRIPTION
                                else None)
    return vue


def _executer_preinscription(db: Session, utilisateur: Utilisateur, payload: dict) -> dict:
    infos = InformationsCandidat(**{k: v for k, v in payload.items() if k != "formation_id"})
    existante = db.scalar(select(Preinscription).where(
        Preinscription.utilisateur_id == utilisateur.id, Preinscription.formation_id == payload["formation_id"]))
    if existante is None:
        p = preinscription_service.creer_brouillon(db, utilisateur, payload["formation_id"], infos)
    elif existante.statut == "brouillon":
        p = preinscription_service.modifier_brouillon(db, utilisateur, existante.id, infos)
    else:
        raise PreinscriptionErreur(f"Une préinscription « {existante.statut} » existe déjà.", 409)
    p = preinscription_service.soumettre(db, utilisateur, p.id, True)
    return {"preinscription_id": p.id, "statut_preinscription": p.statut,
            "message": "Votre préinscription a été soumise."}


def _executer_rendez_vous(db: Session, utilisateur: Utilisateur, payload: dict) -> dict:
    rdv = rendez_vous_service.reserver(db, utilisateur, payload["preinscription_id"], payload["creneau_id"])
    return {"rendez_vous_id": rdv.id, "statut_rendez_vous": rdv.statut, "date_heure": rdv.date_heure.isoformat(),
            "message": "Votre rendez-vous est réservé ; il sera confirmé par le responsable."}


def confirmer(db: Session, utilisateur: Utilisateur, action_id: int, consentement: bool) -> dict:
    """Seul point d'écriture : exécute l'action après vérification du propriétaire, du statut et de l'expiration."""
    _candidat(utilisateur)
    if consentement is not True:
        raise ActionErreur("Le consentement explicite est obligatoire.", 400)
    a = _charger(db, utilisateur, action_id)

    if a.statut == "executee":                      # idempotence : même résultat, aucune nouvelle écriture
        return {"action_id": a.id, "statut": "executee", **(a.resultat or {})}
    if a.statut == "en_execution":
        raise ActionErreur("Cette action est déjà en cours de traitement.", 409)
    if a.statut in ("annulee", "expiree", "echouee"):
        raise ActionErreur(f"Cette action est « {a.statut} » : elle ne peut plus être confirmée.", 409)
    if _expiree(a):
        a.statut, a.date_modification = "expiree", _maintenant()
        db.commit()
        raise ActionErreur("Le récapitulatif a expiré. Refaites votre demande.", 410)
    if a.statut != "a_confirmer":
        raise ActionErreur("Cette action n'a pas encore de récapitulatif complet à confirmer.", 409)

    a.statut, a.date_modification = "en_execution", _maintenant()      # réservation de l'exécution
    payload = dict(a.payload)
    db.commit()

    try:
        resultat = (_executer_preinscription if a.type_action == TYPE_PREINSCRIPTION else _executer_rendez_vous)(
            db, utilisateur, payload)
    except (PreinscriptionErreur, RendezVousErreur) as e:
        db.rollback()
        a = _charger(db, utilisateur, action_id)
        creneau_pris = a.type_action == TYPE_RENDEZ_VOUS and e.status_code == 409 and "créneau" in e.message.lower()
        if creneau_pris:                            # le candidat peut choisir un autre créneau
            nouveau = {k: v for k, v in a.payload.items() if k not in ("creneau_id", "propositions")}
            _enregistrer(db, a, nouveau, "collecte")
        else:
            a.statut, a.date_modification = "echouee", _maintenant()
            a.resultat = {"erreur": e.message}
        _journal(db, utilisateur, "action_confirmee", "echec", a)
        db.commit()
        raise ActionErreur(e.message, e.status_code) from e
    except Exception:
        db.rollback()
        a = _charger(db, utilisateur, action_id)
        a.statut, a.date_modification = "echouee", _maintenant()
        db.commit()
        raise

    a = _charger(db, utilisateur, action_id)
    a.statut, a.resultat = "executee", resultat
    a.date_confirmation = a.date_modification = _maintenant()
    _journal(db, utilisateur, "action_confirmee", "ok", a)
    db.commit()
    return {"action_id": a.id, "statut": "executee", **resultat}


def annuler(db: Session, utilisateur: Utilisateur, action_id: int) -> dict:
    _candidat(utilisateur)
    a = _charger(db, utilisateur, action_id)
    if a.statut == "annulee":
        return {"action_id": a.id, "statut": "annulee", "message": "Cette demande était déjà annulée."}
    if a.statut not in ("collecte", "a_confirmer"):
        raise ActionErreur(f"Cette action est « {a.statut} » : elle ne peut plus être annulée.", 409)
    a.statut, a.date_modification = "annulee", _maintenant()
    _journal(db, utilisateur, "action_annulee", "ok", a)
    db.commit()
    return {"action_id": a.id, "statut": "annulee", "message": "La démarche a été annulée. Rien n'a été enregistré."}
