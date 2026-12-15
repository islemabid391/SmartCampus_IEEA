"""Service de la banque de questions et des critères d'évaluation de l'entretien (SA-78).

Règles :
- seul un responsable gère la banque, et seulement pour les formations de SON établissement ;
- une question n'est jamais supprimée : elle est désactivée (les entretiens passés la citent, SA-79/80) ;
- toute modification est revalidée en entier (cohérence type / options / bonne option) et journalisée ;
- une banque est « prête » quand elle a au moins une question active de chaque difficulté et
  des critères actifs dont les poids font 100 %.
"""
from collections import Counter
from decimal import Decimal
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.models.catalogue import Formation
from app.models.entretien import DIFFICULTES, CritereEvaluation, QuestionEntretien
from app.models.utilisateur import Utilisateur
from app.schemas.entretien import (
    CritereCreate,
    CritereUpdate,
    QuestionCreate,
    QuestionUpdate,
    ResumeBanque,
)
from app.services.audit_service import journaliser

POIDS_TOTAL_ATTENDU = Decimal("100")


class BanqueErreur(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _erreur_validation(e: ValidationError) -> BanqueErreur:
    messages = "; ".join(err["msg"].removeprefix("Value error, ") for err in e.errors())
    return BanqueErreur(messages, 422)


def _journal(db: Session, user: Utilisateur, evenement: str, **details) -> None:
    journaliser(db, trace_id=uuid4().hex, evenement=evenement, statut="ok",
                utilisateur_id=user.id, details=details)


def _formation_du_responsable(db: Session, responsable: Utilisateur, formation_id: int) -> Formation:
    if responsable is None or not responsable.actif or responsable.role != Role.RESPONSABLE:
        raise BanqueErreur("Accès refusé pour votre rôle.", 403)
    formation = db.get(Formation, formation_id)
    if formation is None:
        raise BanqueErreur("Formation introuvable.", 404)
    if formation.etablissement_id != responsable.etablissement_id:
        raise BanqueErreur("Cette formation n'appartient pas à votre établissement.", 403)
    return formation


def _question(db: Session, responsable: Utilisateur, question_id: int) -> QuestionEntretien:
    question = db.get(QuestionEntretien, question_id)
    if question is None:
        raise BanqueErreur("Question introuvable.", 404)
    _formation_du_responsable(db, responsable, question.formation_id)
    return question


def _critere(db: Session, responsable: Utilisateur, critere_id: int) -> CritereEvaluation:
    critere = db.get(CritereEvaluation, critere_id)
    if critere is None:
        raise BanqueErreur("Critère introuvable.", 404)
    _formation_du_responsable(db, responsable, critere.formation_id)
    return critere


# ------------------------------------------------------------------------------------------ questions
def lister_questions(db: Session, responsable: Utilisateur, formation_id: int,
                     difficulte: str | None = None, competence: str | None = None,
                     inclure_inactives: bool = False) -> list[QuestionEntretien]:
    _formation_du_responsable(db, responsable, formation_id)
    requete = select(QuestionEntretien).where(QuestionEntretien.formation_id == formation_id)
    if not inclure_inactives:
        requete = requete.where(QuestionEntretien.actif.is_(True))
    if difficulte:
        requete = requete.where(QuestionEntretien.difficulte == difficulte)
    if competence:
        requete = requete.where(QuestionEntretien.competence == competence.strip().lower())
    return list(db.scalars(requete.order_by(QuestionEntretien.difficulte, QuestionEntretien.id)))


def lire_question(db: Session, responsable: Utilisateur, question_id: int) -> QuestionEntretien:
    return _question(db, responsable, question_id)


def creer_question(db: Session, responsable: Utilisateur, formation_id: int,
                   data: QuestionCreate) -> QuestionEntretien:
    _formation_du_responsable(db, responsable, formation_id)
    question = QuestionEntretien(formation_id=formation_id, cree_par_id=responsable.id,
                                 **data.model_dump())
    db.add(question)
    db.flush()
    _journal(db, responsable, "entretien_question_creee", question_id=question.id,
             formation_id=formation_id, difficulte=question.difficulte)
    db.commit()
    db.refresh(question)
    return question


def modifier_question(db: Session, responsable: Utilisateur, question_id: int,
                      data: QuestionUpdate) -> QuestionEntretien:
    question = _question(db, responsable, question_id)
    changements = data.model_dump(exclude_unset=True)
    actif = changements.pop("actif", None)

    # Passage en question ouverte : on efface les options si elles ne sont pas renvoyées.
    if changements.get("type_question") == "ouverte":
        changements.setdefault("options", None)
        changements.setdefault("bonne_option", None)

    actuel = QuestionCreate.model_fields.keys()
    fusion = {champ: getattr(question, champ) for champ in actuel} | changements
    try:
        valide = QuestionCreate(**fusion)
    except ValidationError as e:
        raise _erreur_validation(e) from e

    for champ, valeur in valide.model_dump().items():
        setattr(question, champ, valeur)
    if actif is not None:
        question.actif = actif
    _journal(db, responsable, "entretien_question_modifiee", question_id=question.id,
             champs=sorted(changements) + (["actif"] if actif is not None else []))
    db.commit()
    db.refresh(question)
    return question


def desactiver_question(db: Session, responsable: Utilisateur, question_id: int) -> None:
    question = _question(db, responsable, question_id)
    question.actif = False
    _journal(db, responsable, "entretien_question_desactivee", question_id=question.id)
    db.commit()


# ------------------------------------------------------------------------------------------ critères
def lister_criteres(db: Session, responsable: Utilisateur, formation_id: int,
                    inclure_inactifs: bool = False) -> list[CritereEvaluation]:
    _formation_du_responsable(db, responsable, formation_id)
    requete = select(CritereEvaluation).where(CritereEvaluation.formation_id == formation_id)
    if not inclure_inactifs:
        requete = requete.where(CritereEvaluation.actif.is_(True))
    return list(db.scalars(requete.order_by(CritereEvaluation.id)))


def _enregistrer_critere(db: Session, critere: CritereEvaluation) -> None:
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise BanqueErreur("Un critère porte déjà ce nom pour cette formation.", 409) from e


def creer_critere(db: Session, responsable: Utilisateur, formation_id: int,
                  data: CritereCreate) -> CritereEvaluation:
    _formation_du_responsable(db, responsable, formation_id)
    critere = CritereEvaluation(formation_id=formation_id, cree_par_id=responsable.id, **data.model_dump())
    db.add(critere)
    _enregistrer_critere(db, critere)
    _journal(db, responsable, "entretien_critere_cree", critere_id=critere.id,
             formation_id=formation_id, poids=str(critere.poids))
    db.commit()
    db.refresh(critere)
    return critere


def modifier_critere(db: Session, responsable: Utilisateur, critere_id: int,
                     data: CritereUpdate) -> CritereEvaluation:
    critere = _critere(db, responsable, critere_id)
    changements = data.model_dump(exclude_unset=True)
    actif = changements.pop("actif", None)
    fusion = {champ: getattr(critere, champ) for champ in CritereCreate.model_fields} | changements
    try:
        valide = CritereCreate(**fusion)
    except ValidationError as e:
        raise _erreur_validation(e) from e
    for champ, valeur in valide.model_dump().items():
        setattr(critere, champ, valeur)
    if actif is not None:
        critere.actif = actif
    _enregistrer_critere(db, critere)
    _journal(db, responsable, "entretien_critere_modifie", critere_id=critere.id,
             champs=sorted(changements) + (["actif"] if actif is not None else []))
    db.commit()
    db.refresh(critere)
    return critere


def desactiver_critere(db: Session, responsable: Utilisateur, critere_id: int) -> None:
    critere = _critere(db, responsable, critere_id)
    critere.actif = False
    _journal(db, responsable, "entretien_critere_desactive", critere_id=critere.id)
    db.commit()


# ------------------------------------------------------------------------------------------ état
def etat_banque(db: Session, formation_id: int) -> ResumeBanque:
    """Sans contrôle d'accès : réutilisé par l'entretien (SA-79) pour savoir s'il peut commencer."""
    questions = db.scalars(select(QuestionEntretien).where(
        QuestionEntretien.formation_id == formation_id, QuestionEntretien.actif.is_(True))).all()
    criteres = db.scalars(select(CritereEvaluation).where(
        CritereEvaluation.formation_id == formation_id, CritereEvaluation.actif.is_(True))).all()

    par_difficulte = {d: 0 for d in DIFFICULTES} | dict(Counter(q.difficulte for q in questions))
    poids_total = sum((Decimal(c.poids) for c in criteres), Decimal("0"))

    problemes = [f"Aucune question active de difficulté « {d} »." for d in DIFFICULTES
                 if par_difficulte[d] == 0]
    if not criteres:
        problemes.append("Aucun critère d'évaluation actif.")
    elif poids_total != POIDS_TOTAL_ATTENDU:
        problemes.append(f"La somme des poids des critères actifs vaut {poids_total} % au lieu de 100 %.")

    return ResumeBanque(
        formation_id=formation_id,
        questions_actives=len(questions),
        par_difficulte=par_difficulte,
        par_competence=dict(Counter(q.competence for q in questions)),
        criteres_actifs=len(criteres),
        poids_total=poids_total,
        prete=not problemes,
        problemes=problemes,
    )


def resume_banque(db: Session, responsable: Utilisateur, formation_id: int) -> ResumeBanque:
    _formation_du_responsable(db, responsable, formation_id)
    return etat_banque(db, formation_id)