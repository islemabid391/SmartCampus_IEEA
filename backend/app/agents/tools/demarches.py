"""Outils de démarches : préinscription et rendez-vous (SA-76).

Ce sont des outils de PRÉPARATION (niveau 2, `prepare_seulement`) : ils collectent les informations
au fil de la conversation et produisent un récapitulatif, mais n'écrivent jamais dans le dossier
du candidat. L'enregistrement réel n'a lieu qu'après sa confirmation explicite via
`POST /api/v1/me/actions/{id}/confirmer`. L'identité vient du contexte authentifié, jamais du LLM.
"""
from __future__ import annotations

from typing import Any

from pydantic import Field, model_validator

from app.agents.tools.base import (
    NiveauAction, OutilEntree, StatutOutil, ToolContext, ToolResult, ToolSpec,
)
from app.core.roles import Role
from app.models.utilisateur import Utilisateur
from app.services import action_agent_service as actions
from app.services import catalogue_service
from app.services.action_agent_service import ActionErreur

NOM_PREINSCRIPTION = "preparer_preinscription"
NOM_RENDEZ_VOUS = "preparer_rendez_vous"
NOMS_DEMARCHES = frozenset({NOM_PREINSCRIPTION, NOM_RENDEZ_VOUS})

WF_ADMISSION = "admission"
WF_SUIVI = "suivi"
TIMEOUT_PREPARATION_S = 5.0


class ArgsPreinscription(OutilEntree):
    formation_id: int | None = Field(default=None, gt=0, description="Identifiant de la formation, s'il est connu")
    formation: str | None = Field(default=None, min_length=2, max_length=120,
                                  description="Nom ou code de la formation visée, tel que cité par le candidat")
    telephone: str | None = Field(default=None, max_length=30, description="Numéro de téléphone du candidat")
    date_naissance: str | None = Field(default=None, max_length=30,
                                       description="Date de naissance au format AAAA-MM-JJ")
    nationalite: str | None = Field(default=None, max_length=80, description="Nationalité du candidat")
    ville: str | None = Field(default=None, max_length=100, description="Ville de résidence")
    niveau_etudes: str | None = Field(default=None, max_length=20,
                                      description="Niveau d'études : bac, bac+1, bac+2, licence, master ou autre")
    diplome_obtenu: str | None = Field(default=None, max_length=200, description="Diplôme obtenu ou préparé")
    etablissement_origine: str | None = Field(default=None, max_length=200,
                                              description="Établissement où le diplôme a été obtenu")
    annee_obtention: int | None = Field(default=None, description="Année d'obtention du diplôme")
    moyenne: float | None = Field(default=None, description="Moyenne obtenue, sur 20")
    motivation: str | None = Field(default=None, max_length=2000, description="Motivation du candidat, en une phrase")


class ArgsRendezVous(OutilEntree):
    numero_creneau: int | None = Field(
        default=None, ge=1, le=5,
        description="Numéro du créneau choisi dans la liste proposée (1 à 5) ; vide pour voir les créneaux libres")
    preinscription_id: int | None = Field(
        default=None, gt=0, description="Identifiant de la préinscription, seulement si le candidat en a plusieurs")


def _candidat(ctx: ToolContext) -> Utilisateur | None:
    if ctx.role != Role.CANDIDAT or ctx.utilisateur_id is None or ctx.conversation_id is None:
        return None
    return ctx.db.get(Utilisateur, ctx.utilisateur_id)


def _refus(nom: str, e: ActionErreur) -> ToolResult:
    return ToolResult.echec(nom, StatutOutil.REFUSE, e.message)


def _resultat(nom: str, retour: dict[str, Any]) -> ToolResult:
    if retour["statut"] == "a_confirmer":
        return ToolResult(outil=nom, statut=StatutOutil.CONFIRMATION_REQUISE, donnees=retour,
                          message="Récapitulatif prêt : le candidat doit confirmer explicitement.")
    return ToolResult(outil=nom, statut=StatutOutil.CLARIFICATION_REQUISE, donnees=retour,
                      message="Informations à compléter : poser seulement la question indiquée.")


def _resoudre_formation(ctx: ToolContext, args: ArgsPreinscription) -> tuple[int | None, ToolResult | None]:
    if args.formation_id is not None:
        trouvee = catalogue_service.get_formation_publiee(ctx.db, args.formation_id)
        return (trouvee[0].id, None) if trouvee else (None, ToolResult.vide(
            NOM_PREINSCRIPTION, "Aucune formation publiée ne correspond à cet identifiant."))
    texte = (args.formation or "").strip()
    if not texte:
        return None, None
    trouvees = catalogue_service.rechercher_formations_par_nom(ctx.db, texte, 5)
    exactes = [t for t in trouvees if texte.lower() in (t[0].nom.lower(), t[0].code.lower())]
    if len(exactes) == 1:
        trouvees = exactes
    if len(trouvees) == 1:
        return trouvees[0][0].id, None
    if not trouvees:
        return None, ToolResult.vide(NOM_PREINSCRIPTION, "Aucune formation publiée ne correspond à la demande.")
    return None, ToolResult.clarification(
        NOM_PREINSCRIPTION,
        [{"nom": f.nom, "etablissement": e.code} for f, e in trouvees],
        "Plusieurs formations correspondent : demander au candidat laquelle il vise.")


def _preparer_preinscription(ctx: ToolContext, args: ArgsPreinscription) -> ToolResult:
    candidat = _candidat(ctx)
    if candidat is None:
        return ToolResult.echec(NOM_PREINSCRIPTION, StatutOutil.REFUSE,
                                "Une préinscription nécessite un compte candidat connecté.")
    formation_id, resultat = _resoudre_formation(ctx, args)
    if resultat is not None:
        return resultat
    infos = args.model_dump(exclude_none=True, exclude={"formation_id", "formation"})
    try:
        return _resultat(NOM_PREINSCRIPTION, actions.preparer_preinscription(
            ctx.db, candidat, ctx.conversation_id, formation_id, infos))
    except ActionErreur as e:
        if e.status_code == 422:                    # formation à préciser
            return ToolResult.clarification(NOM_PREINSCRIPTION, [], e.message)
        return _refus(NOM_PREINSCRIPTION, e)


def _preparer_rendez_vous(ctx: ToolContext, args: ArgsRendezVous) -> ToolResult:
    candidat = _candidat(ctx)
    if candidat is None:
        return ToolResult.echec(NOM_RENDEZ_VOUS, StatutOutil.REFUSE,
                                "Un rendez-vous nécessite un compte candidat connecté.")
    try:
        return _resultat(NOM_RENDEZ_VOUS, actions.preparer_rendez_vous(
            ctx.db, candidat, ctx.conversation_id, args.preinscription_id, args.numero_creneau))
    except ActionErreur as e:
        if e.status_code == 422:
            return ToolResult.clarification(NOM_RENDEZ_VOUS, [], e.message)
        return _refus(NOM_RENDEZ_VOUS, e)


def _spec(nom, description, exemples, schema, handler) -> ToolSpec:
    return ToolSpec(
        nom=nom, description=description, exemples=exemples, schema_entree=schema,
        niveau=NiveauAction.OFFICIELLE, roles_autorises=frozenset({Role.CANDIDAT}),
        workflows=frozenset({WF_ADMISSION, WF_SUIVI}), timeout_s=TIMEOUT_PREPARATION_S,
        handler=handler, prepare_seulement=True,
    )


OUTILS_DEMARCHES: tuple[ToolSpec, ...] = (
    _spec(
        NOM_PREINSCRIPTION,
        "Prépare la préinscription du candidat : retient ce qu'il vient de dire (formation, téléphone, "
        "diplôme, moyenne...), indique la prochaine question ou présente le récapitulatif à confirmer. "
        "N'enregistre rien. À utiliser pour « je veux me préinscrire » ou pour chaque réponse du candidat.",
        ("Je veux me préinscrire en licence informatique", "ma moyenne est 14.5", "nheb na3mel préinscription"),
        ArgsPreinscription, _preparer_preinscription,
    ),
    _spec(
        NOM_RENDEZ_VOUS,
        "Propose les créneaux de rendez-vous libres puis prépare la réservation du créneau choisi "
        "(par son numéro). N'enregistre rien. À utiliser pour « je veux un rendez-vous » ou pour choisir un créneau.",
        ("Je veux prendre rendez-vous", "le créneau numéro 2", "nheb rendez-vous"),
        ArgsRendezVous, _preparer_rendez_vous,
    ),
)
