"""Entretien interactif (SA-79, story SA-77) : l'agent pose les questions une par une.

Déroulement :
1. le candidat démarre un entretien pour une formation à laquelle il est préinscrit
   (préinscription soumise ou en cours) ; s'il en a déjà un en cours, il le reprend ;
2. l'agent choisit la question suivante dans la banque de la formation (SA-78) :
   - la difficulté suit un plan progressif (facile → moyen → difficile) ;
   - une mauvaise réponse à une question à choix multiple fait redescendre d'un niveau ;
   - parmi les questions possibles, il préfère une compétence encore peu évaluée ;
   - si la banque n'a plus de question du niveau voulu, il en GÉNÈRE une avec le LLM
     (validée comme une question de la banque), sinon il prend le niveau le plus proche ;
3. chaque réponse est enregistrée avec une copie de la question posée ; la progression est
   conservée en base : le candidat peut quitter et reprendre plus tard ;
4. l'entretien se termine quand le nombre de questions prévu est atteint (ou si plus aucune
   question n'est disponible). L'évaluation et le rapport viennent ensuite (SA-80).

Le candidat ne voit jamais la réponse de référence ni la bonne option.
"""
import json
import logging
import random
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.roles import Role
from app.models.catalogue import Formation
from app.models.entretien import DIFFICULTES, QuestionEntretien
from app.models.session_entretien import ReponseEntretien, SessionEntretien
from app.models.utilisateur import Preinscription, Utilisateur
from app.schemas.entretien import QuestionCreate
from app.schemas.session_entretien import (
    EntretienDetail,
    EntretienVue,
    QuestionPosee,
    ReponseCandidat,
    ReponseDetail,
)
from app.services import llm_service
from app.services.audit_service import journaliser

logger = logging.getLogger(__name__)

STATUTS_PREINSCRIPTION_OK = ("soumise", "en_cours")
POINTS_PAR_DIFFICULTE = {"facile": Decimal("1"), "moyen": Decimal("2"), "difficile": Decimal("3")}


class EntretienErreur(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _journal(db: Session, user: Utilisateur, evenement: str, **details) -> None:
    journaliser(db, trace_id=uuid4().hex, evenement=evenement, statut="ok",
                utilisateur_id=user.id, details=details)


# ============================================================================== l'agent d'entretien
def plan_difficultes(nb_questions: int) -> list[str]:
    """Plan progressif : le premier tiers facile, le deuxième moyen, le dernier difficile."""
    return [DIFFICULTES[min(2, i * 3 // nb_questions)] for i in range(nb_questions)]


def difficulte_cible(plan: list[str], posees: list[ReponseEntretien]) -> str:
    """Niveau visé pour la prochaine question.

    Adaptation : si la dernière question était à choix multiple et que la réponse est fausse,
    on redescend d'un niveau par rapport au plan (jamais sous « facile »).
    """
    cible = plan[min(len(posees), len(plan) - 1)]
    derniere = posees[-1] if posees else None
    if (derniere is not None and derniere.type_question == "choix_multiple"
            and derniere.reponse_option is not None and derniere.reponse_option != derniere.bonne_option):
        cible = DIFFICULTES[max(0, DIFFICULTES.index(cible) - 1)]
    return cible


def _ordre_de_proximite(cible: str) -> list[str]:
    """Niveaux à essayer quand le niveau visé est épuisé : le plus proche d'abord."""
    i = DIFFICULTES.index(cible)
    return sorted(DIFFICULTES, key=lambda d: (abs(DIFFICULTES.index(d) - i), DIFFICULTES.index(d)))


def choisir_dans_la_banque(candidates: list[QuestionEntretien], posees: list[ReponseEntretien],
                           difficulte: str, graine: int) -> QuestionEntretien | None:
    """Question de la difficulté voulue, pas encore posée, sur la compétence la moins évaluée."""
    deja = {r.question_id for r in posees if r.question_id is not None}
    possibles = [q for q in candidates if q.difficulte == difficulte and q.id not in deja]
    if not possibles:
        return None
    evaluees = Counter(r.competence for r in posees)
    moins_vue = min(evaluees.get(q.competence, 0) for q in possibles)
    finalistes = sorted((q for q in possibles if evaluees.get(q.competence, 0) == moins_vue), key=lambda q: q.id)
    return random.Random(graine).choice(finalistes)          # graine fixe : choix reproductible


SYSTEME_GENERATION = """Tu prépares UNE question d'entretien d'admission pour une formation universitaire.
Réponds uniquement avec un objet JSON valide, sans texte autour :
{"enonce": "...", "reponse_reference": "...", "elements_attendus": ["...", "..."], "competence": "..."}
Règles :
- une question ouverte, claire, en français, adaptée au niveau de difficulté demandé ;
- "reponse_reference" : la réponse attendue, en deux ou trois phrases ;
- "elements_attendus" : 2 à 5 idées clés qu'une bonne réponse doit contenir ;
- "competence" : un ou deux mots (ex. « algorithmique », « motivation ») ;
- ne reprends aucune des questions déjà posées ;
- aucune question personnelle sensible (santé, religion, opinions politiques, situation familiale)."""


def _json_du_llm(texte: str) -> dict:
    texte = re.sub(r"^```(?:json)?\s*|\s*```$", "", (texte or "").strip())
    return json.loads(texte)


def generer_question(formation: Formation, difficulte: str, posees: list[ReponseEntretien]) -> dict | None:
    """Question ouverte générée par le LLM, validée comme une question de la banque. None si échec."""
    demande = {
        "formation": formation.nom,
        "cycle": formation.cycle,
        "difficulte": difficulte,
        "competences_deja_evaluees": sorted({r.competence for r in posees}),
        "questions_deja_posees": [r.enonce for r in posees],
    }
    try:
        reponse = llm_service.appeler_llm([
            {"role": "system", "content": SYSTEME_GENERATION},
            {"role": "user", "content": json.dumps(demande, ensure_ascii=False)},
        ])
        if reponse.tronquee:
            return None
        brut = _json_du_llm(reponse.texte)
        question = QuestionCreate(
            enonce=brut.get("enonce", ""),
            reponse_reference=brut.get("reponse_reference", ""),
            elements_attendus=brut.get("elements_attendus") or [],
            competence=brut.get("competence") or "general",
            difficulte=difficulte,
            type_question="ouverte",
            points=POINTS_PAR_DIFFICULTE[difficulte],
        )
    except (llm_service.LLMError, json.JSONDecodeError, ValidationError, TypeError, AttributeError) as erreur:
        logger.warning("Entretien : génération de question impossible (%s).", type(erreur).__name__)
        return None
    if question.enonce.lower() in {r.enonce.lower() for r in posees}:
        return None
    return question.model_dump()


def _poser_question_suivante(db: Session, session: SessionEntretien, formation: Formation) -> ReponseEntretien | None:
    """Choisit (ou génère) la prochaine question et l'enregistre. None : plus aucune question possible."""
    posees = _reponses(db, session.id)
    banque = db.scalars(select(QuestionEntretien).where(
        QuestionEntretien.formation_id == session.formation_id, QuestionEntretien.actif.is_(True))).all()
    cible = difficulte_cible(plan_difficultes(session.nb_questions_prevues), posees)
    ordre = len(posees) + 1
    graine = session.id * 1000 + ordre

    copie, question_id, origine = None, None, "banque"
    question = choisir_dans_la_banque(banque, posees, cible, graine)
    if question is None and settings.entretien_generation_active:
        copie = generer_question(formation, cible, posees)
        origine = "generee"
    if question is None and copie is None:
        for niveau in _ordre_de_proximite(cible)[1:]:
            question = choisir_dans_la_banque(banque, posees, niveau, graine)
            if question is not None:
                origine = "banque"
                break
    if question is not None:
        question_id = question.id
        copie = {champ: getattr(question, champ) for champ in (
            "enonce", "type_question", "options", "bonne_option", "reponse_reference",
            "elements_attendus", "competence", "difficulte", "points")}
    if copie is None:
        return None

    nouvelle = ReponseEntretien(session_id=session.id, ordre=ordre, origine=origine, question_id=question_id,
                                **{k: copie[k] for k in (
                                    "enonce", "type_question", "options", "bonne_option", "reponse_reference",
                                    "elements_attendus", "competence", "difficulte", "points")})
    db.add(nouvelle)
    db.flush()
    return nouvelle


# ============================================================================== lecture
def _reponses(db: Session, session_id: int) -> list[ReponseEntretien]:
    return list(db.scalars(select(ReponseEntretien).where(ReponseEntretien.session_id == session_id)
                           .order_by(ReponseEntretien.ordre)))


def _question_courante(reponses: list[ReponseEntretien]) -> ReponseEntretien | None:
    return next((r for r in reponses if r.date_reponse is None), None)


def vue(db: Session, session: SessionEntretien) -> EntretienVue:
    reponses = _reponses(db, session.id)
    courante = _question_courante(reponses) if session.statut == "en_cours" else None
    repondues = sum(1 for r in reponses if r.date_reponse is not None)
    formation = db.get(Formation, session.formation_id)
    return EntretienVue(
        id=session.id, formation_id=session.formation_id, formation=formation.nom if formation else "",
        statut=session.statut, nb_questions_prevues=session.nb_questions_prevues,
        questions_posees=len(reponses), questions_repondues=repondues,
        progression=round(100 * repondues / session.nb_questions_prevues),
        question_courante=QuestionPosee(
            ordre=courante.ordre, enonce=courante.enonce, type_question=courante.type_question,
            options=courante.options, competence=courante.competence, difficulte=courante.difficulte,
        ) if courante else None,
        date_debut=session.date_debut, date_derniere_activite=session.date_derniere_activite,
        date_fin=session.date_fin,
    )


def _session_du_candidat(db: Session, candidat: Utilisateur, session_id: int,
                         verrouiller: bool = False) -> SessionEntretien:
    requete = select(SessionEntretien).where(SessionEntretien.id == session_id)
    if verrouiller:
        requete = requete.with_for_update()          # deux réponses simultanées : une seule passe
    session = db.scalar(requete)
    if session is None or session.utilisateur_id != candidat.id:
        raise EntretienErreur("Entretien introuvable.", 404)
    return session


def _verifier_candidat(candidat: Utilisateur | None) -> None:
    if candidat is None or not candidat.actif or candidat.role != Role.CANDIDAT:
        raise EntretienErreur("Accès refusé pour votre rôle.", 403)


# ============================================================================== candidat
def demarrer(db: Session, candidat: Utilisateur, formation_id: int) -> tuple[SessionEntretien, bool]:
    """Démarre un entretien, ou reprend celui en cours. Retour : (session, nouvelle ?)."""
    _verifier_candidat(candidat)
    formation = db.get(Formation, formation_id)
    if formation is None:
        raise EntretienErreur("Formation introuvable.", 404)

    en_cours = db.scalar(select(SessionEntretien).where(
        SessionEntretien.utilisateur_id == candidat.id, SessionEntretien.formation_id == formation_id,
        SessionEntretien.statut == "en_cours"))
    if en_cours is not None:
        return en_cours, False                                  # reprise : la progression est conservée

    preinscription = db.scalar(select(Preinscription).where(
        Preinscription.utilisateur_id == candidat.id, Preinscription.formation_id == formation_id,
        Preinscription.statut.in_(STATUTS_PREINSCRIPTION_OK)))
    if preinscription is None:
        raise EntretienErreur("L'entretien est ouvert aux candidats dont la préinscription à cette "
                              "formation est soumise.", 409)

    nb_banque = db.scalar(select(func.count()).select_from(QuestionEntretien).where(
        QuestionEntretien.formation_id == formation_id, QuestionEntretien.actif.is_(True)))
    if not nb_banque and not settings.entretien_generation_active:
        raise EntretienErreur("Aucune question n'est encore disponible pour cette formation.", 409)

    session = SessionEntretien(utilisateur_id=candidat.id, formation_id=formation_id,
                               preinscription_id=preinscription.id,
                               nb_questions_prevues=settings.entretien_nb_questions)
    db.add(session)
    try:
        db.flush()
    except IntegrityError as e:                                  # démarrage simultané : un seul gagne
        db.rollback()
        raise EntretienErreur("Un entretien est déjà en cours pour cette formation.", 409) from e

    if _poser_question_suivante(db, session, formation) is None:
        db.rollback()
        raise EntretienErreur("Aucune question n'a pu être préparée pour cette formation.", 503)
    _journal(db, candidat, "entretien_demarre", session_id=session.id, formation_id=formation_id)
    db.commit()
    db.refresh(session)
    return session, True


def repondre(db: Session, candidat: Utilisateur, session_id: int, data: ReponseCandidat) -> SessionEntretien:
    """Enregistre la réponse à la question courante, puis pose la suivante ou termine l'entretien."""
    _verifier_candidat(candidat)
    session = _session_du_candidat(db, candidat, session_id, verrouiller=True)
    if session.statut != "en_cours":
        raise EntretienErreur("Cet entretien n'est plus en cours.", 409)
    reponses = _reponses(db, session.id)
    question = _question_courante(reponses)
    if question is None:
        raise EntretienErreur("Aucune question n'attend de réponse.", 409)

    if question.type_question == "choix_multiple":
        if data.reponse_option is None or data.reponse_option >= len(question.options or []):
            raise EntretienErreur("Choisissez une des options proposées (numéro à partir de 0).", 422)
        question.reponse_option = data.reponse_option
    else:
        if data.reponse_texte is None:
            raise EntretienErreur("Cette question attend une réponse écrite.", 422)
        question.reponse_texte = data.reponse_texte

    maintenant = _maintenant()
    question.date_reponse = maintenant
    session.date_derniere_activite = maintenant
    db.flush()

    repondues = sum(1 for r in reponses if r.date_reponse is not None)
    formation = db.get(Formation, session.formation_id)
    if repondues >= session.nb_questions_prevues or _poser_question_suivante(db, session, formation) is None:
        session.statut = "terminee"
        session.date_fin = maintenant
        _journal(db, candidat, "entretien_termine", session_id=session.id, questions=repondues)
    db.commit()
    db.refresh(session)
    return session


def abandonner(db: Session, candidat: Utilisateur, session_id: int) -> SessionEntretien:
    _verifier_candidat(candidat)
    session = _session_du_candidat(db, candidat, session_id, verrouiller=True)
    if session.statut != "en_cours":
        raise EntretienErreur("Cet entretien n'est plus en cours.", 409)
    session.statut = "abandonnee"
    session.date_fin = _maintenant()
    _journal(db, candidat, "entretien_abandonne", session_id=session.id)
    db.commit()
    db.refresh(session)
    return session


def lire(db: Session, candidat: Utilisateur, session_id: int) -> SessionEntretien:
    _verifier_candidat(candidat)
    return _session_du_candidat(db, candidat, session_id)


def lister_candidat(db: Session, candidat: Utilisateur) -> list[SessionEntretien]:
    _verifier_candidat(candidat)
    return list(db.scalars(select(SessionEntretien).where(SessionEntretien.utilisateur_id == candidat.id)
                           .order_by(SessionEntretien.date_debut.desc())))


# ============================================================================== responsable
def _verifier_responsable(responsable: Utilisateur | None) -> None:
    if responsable is None or not responsable.actif or responsable.role != Role.RESPONSABLE:
        raise EntretienErreur("Accès refusé pour votre rôle.", 403)


def lister_responsable(db: Session, responsable: Utilisateur, formation_id: int | None = None,
                       statut: str | None = None) -> list[SessionEntretien]:
    """Entretiens des formations de l'établissement du responsable."""
    _verifier_responsable(responsable)
    requete = (select(SessionEntretien).join(Formation, Formation.id == SessionEntretien.formation_id)
               .where(Formation.etablissement_id == responsable.etablissement_id))
    if formation_id is not None:
        requete = requete.where(SessionEntretien.formation_id == formation_id)
    if statut is not None:
        requete = requete.where(SessionEntretien.statut == statut)
    return list(db.scalars(requete.order_by(SessionEntretien.date_debut.desc())))


def detail_responsable(db: Session, responsable: Utilisateur, session_id: int) -> EntretienDetail:
    _verifier_responsable(responsable)
    session = db.get(SessionEntretien, session_id)
    formation = db.get(Formation, session.formation_id) if session else None
    if session is None or formation is None:
        raise EntretienErreur("Entretien introuvable.", 404)
    if formation.etablissement_id != responsable.etablissement_id:
        raise EntretienErreur("Cet entretien concerne une formation d'un autre établissement.", 403)
    return EntretienDetail(**vue(db, session).model_dump(), utilisateur_id=session.utilisateur_id,
                           reponses=[ReponseDetail.model_validate(r) for r in _reponses(db, session.id)])