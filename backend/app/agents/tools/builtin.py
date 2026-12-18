"""Outils métier de lecture (SA-62, étape 2).

Tous les outils de ce module sont de niveau 0 (lecture seule) et ne renvoient que des
données publiées. Ce sont de fines couches au-dessus des services existants : la logique
métier reste dans `services/`, jamais dans les outils ni dans les prompts.

Les montants et les conditions d'accès viennent de ces outils structurés, pas du RAG :
un chiffre administratif ne doit pas dépendre d'une recherche vectorielle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field, model_validator


from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    SourceRef,
    StatutOutil,
    ToolContext,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.registry import ToolRegistry
from app.core.roles import Role
from app.models.catalogue import Etablissement, Formation
from app.models.utilisateur import Conversation
from app.services import catalogue_service, memoire_service, orientation_service
from app.services.condition_admission_service import get_conditions_admission_officielles
from app.services.tarif_service import get_tarifs_officiels

# --- Rôles et workflows (valeurs alignées sur WorkflowId de l'architecture) -----------

ROLE_VISITEUR = "visiteur"  # session anonyme : pas de compte, donc absent de core.roles.Role
ROLES_CHAT = frozenset({ROLE_VISITEUR, Role.CANDIDAT})

WF_PROFIL = "profil"
WF_ORIENTATION = "orientation"
WF_RAG = "rag"
WF_ADMISSION = "admission"
WF_SUIVI = "suivi"

TIMEOUT_LECTURE_S = 5.0
LONGUEUR_TEXTE_MAX = 800
# Conditions d'admission : texte officiel à citer en entier (listes de licences admises).
LONGUEUR_CONDITION_MAX = 1500
MAX_CANDIDATS_AMBIGUS = 5
MAX_SPECIALITES = 6        # par formation dans une liste

# --- Arguments -----------------------------------------------------------------------


class ArgsAucun(OutilEntree):
    """Outil sans argument."""


class ArgsListeFormations(OutilEntree):
    cycle: Literal["licence", "prepa", "ingenieur", "autre"] | None = Field(
        default=None, description="Cycle d'études : licence, prepa, ingenieur ou autre"
    )
    etablissement: str | None = Field(
        
        default=None, max_length=20,
        description="Code de l'établissement (par exemple IIT, ISB ou ISA)",
    )
    recherche: str | None = Field(
        default=None, min_length=2, max_length=100,
        description="Domaine cité par le candidat (ex. informatique, gestion, génie civil), sinon vide",
    )


class ArgsFormation(OutilEntree):
    formation_id: int | None = Field(
        default=None, gt=0, description="Identifiant de la formation, s'il est connu"
    )
    formation: str | None = Field(
        default=None, min_length=2, max_length=120,
        description="Nom ou code de la formation, tel que cité par le candidat",
    )

    @model_validator(mode="after")
    def _au_moins_un_critere(self) -> ArgsFormation:
        if self.formation_id is None and not (self.formation and self.formation.strip()):
            raise ValueError("formation_id ou formation est requis")
        return self


# --- Utilitaires ---------------------------------------------------------------------


@dataclass(frozen=True)
class _Resolution:
    formation: Formation | None
    etablissement: Etablissement | None
    candidats: tuple[tuple[Formation, Etablissement], ...] = ()


def _resoudre_formation(db: Any, args: ArgsFormation) -> _Resolution:
    """Retrouve UNE formation publiée à partir d'un identifiant ou d'un nom."""
    if args.formation_id is not None:
        trouvee = catalogue_service.get_formation_publiee(db, args.formation_id)
        if trouvee:
            return _Resolution(trouvee[0], trouvee[1])
    texte = (args.formation or "").strip()
    if not texte:
        return _Resolution(None, None)
    trouvees = catalogue_service.rechercher_formations_par_nom(db, texte, MAX_CANDIDATS_AMBIGUS)
    exactes = [t for t in trouvees if texte.lower() in (t[0].nom.lower(), t[0].code.lower())]
    if len(exactes) == 1:
        trouvees = exactes
    if len(trouvees) == 1:
        return _Resolution(trouvees[0][0], trouvees[0][1])
    return _Resolution(None, None, tuple(trouvees))


def _non_resolue(outil: str, res: _Resolution) -> ToolResult | None:
    """Résultat à renvoyer si la formation n'a pas pu être identifiée, sinon None."""
    if res.formation is not None:
        return None
    if res.candidats:
        return ToolResult.clarification(
            outil,
            [_resume_formation(f, e) for f, e in res.candidats],
            "Plusieurs formations correspondent : demander au candidat laquelle il vise.",
        )
    return ToolResult.vide(outil, "Aucune formation publiée ne correspond à la demande.")


def _resume_formation(f: Formation, e: Etablissement) -> dict[str, Any]:
    return {
        "id": f.id,
        "code": f.code,
        "nom": f.nom,
        "etablissement": e.code,
        "cycle": f.cycle,
        "duree_annees": f.duree_annees,
    }


def _source_formation(f: Formation) -> SourceRef:
    return SourceRef(type="formation", id=f.id, libelle=f.nom)


def _court(texte: str | None, limite: int = LONGUEUR_TEXTE_MAX) -> str | None:
    if texte is None:
        return None
    texte = texte.strip()
    return texte if len(texte) <= limite else texte[: limite - 1].rstrip() + "…"


def _nombre(valeur: Decimal | None) -> int | float | None:
    """Décimal SQL vers nombre JSON : 5200.00 devient 5200, 12.50 reste 12.5."""
    if valeur is None:
        return None
    return int(valeur) if valeur == valeur.to_integral_value() else float(valeur)


def _date(d: date | None) -> str | None:
    return d.isoformat() if d else None


# --- Outils --------------------------------------------------------------------------

NOM_LISTER = "lister_formations"
NOM_FORMATION = "consulter_formation"
NOM_CONDITIONS = "consulter_conditions_admission"
NOM_TARIFS = "consulter_tarifs"
NOM_PASSERELLES = "consulter_passerelles"
NOM_ETAT = "lire_etat_dossier"
NOM_RECOMMANDER = "recommander_formations"


def _fiches_liste(db: Any, lignes: list[tuple[Formation, Etablissement]],
                  lien: str | None = None) -> list[dict[str, Any]]:
    """Résumé de chaque formation + ses spécialités (sans tarif ni condition : SA-65)."""
    specialites = catalogue_service.get_specialites_par_formation(db, [f.id for f, _ in lignes])
    fiches = []
    for f, e in lignes:
        fiche = _resume_formation(f, e)
        if specialites.get(f.id):                # pas de liste vide : le LLM écrirait « non spécifiées »
            fiche["specialites"] = specialites[f.id][:MAX_SPECIALITES]
        if lien:
            fiche["lien_avec_le_domaine"] = lien
        fiches.append(fiche)
    return fiches


def _lister_formations(ctx: ToolContext, args: ArgsListeFormations) -> ToolResult:
    if args.recherche:
        principales, liees = catalogue_service.lister_formations_par_domaine(
            ctx.db, args.recherche, cycle=args.cycle, etablissement_code=args.etablissement
        )
    else:
        principales = catalogue_service.lister_formations_publiees(
            ctx.db, cycle=args.cycle, etablissement_code=args.etablissement
        )
        liees = []
    if not principales and not liees:
        domaine = f" dans le domaine « {args.recherche} »" if args.recherche else ""
        return ToolResult.vide(NOM_LISTER, f"Aucune formation publiée ne correspond à ces critères{domaine}.")
    # Une seule liste : un petit modèle recopie une liste complète, mais ignore souvent
    # un second groupe. Chaque fiche dit si le domaine est dans le nom ou seulement lié.
    if args.recherche:
        formations = (_fiches_liste(ctx.db, principales, "dans le nom de la formation")
                      + _fiches_liste(ctx.db, liees, "formation liée (le domaine est dans sa description)"))
    else:
        formations = _fiches_liste(ctx.db, principales)
    donnees: dict[str, Any] = {"formations": formations, "nombre": len(formations)}
    if liees:
        donnees["note"] = (
            "Présenter TOUTES les formations de la liste : d'abord celles dont le nom cite le domaine, "
            "puis les formations liées (ex. cycle préparatoire qui mène au cycle ingénieur)."
        )
    toutes = principales + liees
    return ToolResult.ok(NOM_LISTER, donnees, [_source_formation(f) for f, _ in toutes])
def _consulter_formation(ctx: ToolContext, args: ArgsFormation) -> ToolResult:
    res = _resoudre_formation(ctx.db, args)
    if (echec := _non_resolue(NOM_FORMATION, res)) is not None:
        return echec
    f, e = res.formation, res.etablissement
    fiche = {
        **_resume_formation(f, e),
        "etablissement_nom": e.nom,
        "modalites": f.modalites,
        "langue": f.langue,
        "description": _court(f.description),
        "debouches": _court(f.debouches),
        "specialites": [s.nom for s in catalogue_service.get_specialites(ctx.db, f.id)],
    }
    return ToolResult.ok(NOM_FORMATION, {"formation": fiche}, [_source_formation(f)])


def _consulter_conditions(ctx: ToolContext, args: ArgsFormation) -> ToolResult:
    res = _resoudre_formation(ctx.db, args)
    if (echec := _non_resolue(NOM_CONDITIONS, res)) is not None:
        return echec
    f, e = res.formation, res.etablissement
    conditions = get_conditions_admission_officielles(ctx.db, f.id)
    if not conditions:
        return ToolResult.vide(NOM_CONDITIONS, f"Aucune condition d'admission publiée pour {f.nom}.")
    donnees = {
        "formation": _resume_formation(f, e),
        "conditions": [
            {
                "type": c.type,
                "description": _court(c.description, LONGUEUR_CONDITION_MAX),
                "valeur_min": _nombre(c.valeur_min),
                "niveau_requis": c.niveau_requis,
                "valide_du": _date(c.valide_du),
                "valide_au": _date(c.valide_au),
            }
            for c in conditions
        ],
    }
    sources = [
        SourceRef(type="condition_admission", id=c.id, libelle=f"{f.nom} - {c.type}")
        for c in conditions
    ]
    return ToolResult.ok(NOM_CONDITIONS, donnees, sources)


def _consulter_tarifs(ctx: ToolContext, args: ArgsFormation) -> ToolResult:
    res = _resoudre_formation(ctx.db, args)
    if (echec := _non_resolue(NOM_TARIFS, res)) is not None:
        return echec
    f, e = res.formation, res.etablissement
    tarifs = get_tarifs_officiels(ctx.db, f.id)
    if not tarifs:
        return ToolResult.vide(NOM_TARIFS, f"Aucun tarif publié pour {f.nom}.")
    donnees = {
        "formation": _resume_formation(f, e),
        "tarifs": [
            {
                "frais_scolarite": _nombre(t.frais_scolarite),
                "devise": t.devise,
                "modalites_paiement": _court(t.modalites_paiement),
                "valide_du": _date(t.valide_du),
                "valide_au": _date(t.valide_au),
            }
            for t in tarifs
        ],
    }
    sources = [SourceRef(type="tarif", id=t.id, libelle=f"{f.nom} - tarif") for t in tarifs]
    return ToolResult.ok(NOM_TARIFS, donnees, sources)


def _consulter_passerelles(ctx: ToolContext, args: ArgsFormation) -> ToolResult:
    res = _resoudre_formation(ctx.db, args)
    if (echec := _non_resolue(NOM_PASSERELLES, res)) is not None:
        return echec
    f, e = res.formation, res.etablissement
    passerelles = catalogue_service.get_passerelles_publiees(ctx.db, f.id)
    if not passerelles:
        return ToolResult.vide(NOM_PASSERELLES, f"Aucune passerelle publiée depuis {f.nom}.")
    donnees = {
        "formation": _resume_formation(f, e),
        "passerelles": [
            {"formation_cible": p.formation_cible, "conditions": _court(p.conditions)}
            for p in passerelles
        ],
    }
    sources = [
        SourceRef(type="passerelle", id=p.id, libelle=f"{f.nom} vers {p.formation_cible}")
        for p in passerelles
    ]
    return ToolResult.ok(NOM_PASSERELLES, donnees, sources)


def _conversation_appartient(conversation: Any, ctx: ToolContext) -> bool:
    """Contrôle d'accès refait dans l'outil, même si l'endpoint l'a déjà fait."""
    par_session = ctx.session_id is not None and conversation.session_id == ctx.session_id
    par_compte = ctx.utilisateur_id is not None and conversation.utilisateur_id == ctx.utilisateur_id
    return par_session or par_compte


def _lire_etat_dossier(ctx: ToolContext, args: ArgsAucun) -> ToolResult:
    conversation = ctx.db.get(Conversation, ctx.conversation_id) if ctx.conversation_id else None
    if conversation is None or not _conversation_appartient(conversation, ctx):
        return ToolResult.echec(NOM_ETAT, StatutOutil.REFUSE, "Conversation introuvable ou non autorisée.")
    manquantes = orientation_service.champs_manquants(memoire_service.get_memoire(conversation))   # SA-66
    return ToolResult.ok(
        NOM_ETAT,
        {
            "profil_connu": memoire_service.get_memoire(conversation),
            "informations_manquantes": manquantes,
            "profil_complet": not manquantes,
        },
    )

def _profil_candidat(ctx: ToolContext, conversation: Any) -> dict:
    """Profil utilisé pour l'orientation : UNIQUEMENT ce qui a été dit dans cette conversation.

    Le profil enregistré sur le compte n'est jamais chargé : si quelqu'un discute depuis le
    compte d'un autre étudiant, la conversation ne doit pas révéler ni utiliser ses informations.
    """
    return memoire_service.get_memoire(conversation)


def _fiche_recommandation(ev: orientation_service.Evaluation) -> dict[str, Any]:
    return {
        **_resume_formation(ev.formation, ev.etablissement),
        "score": ev.score,
        "compatibilite": orientation_service.compatibilite(ev.score),
        "raisons": ev.raisons,
        "prerequis": ev.prerequis,
        "a_verifier": ev.a_verifier,
    }


def _recommander_formations(ctx: ToolContext, args: ArgsAucun) -> ToolResult:
    conversation = ctx.db.get(Conversation, ctx.conversation_id) if ctx.conversation_id else None
    if conversation is None or not _conversation_appartient(conversation, ctx):
        return ToolResult.echec(NOM_RECOMMANDER, StatutOutil.REFUSE, "Conversation introuvable ou non autorisée.")
    profil = _profil_candidat(ctx, conversation)
    resultat = orientation_service.recommander(ctx.db, profil)

    if not resultat.complet:                      # SA-66 : profil incomplet → une question
        return ToolResult(
            outil=NOM_RECOMMANDER,
            statut=StatutOutil.CLARIFICATION_REQUISE,
            donnees={
                "informations_manquantes": [orientation_service.LIBELLES[c] for c in resultat.champs_manquants],
                "question_a_poser": resultat.question,
            },
            message=f"Profil incomplet : pose seulement cette question au candidat : {resultat.question}",
        )
    ecartees = [
        {"nom": ev.formation.nom, "etablissement": ev.etablissement.code, "raison": ev.exclusion}
        for ev in resultat.ecartees
    ]
    if not resultat.recommandations:
        raisons = "; ".join(f"{e['nom']} : {e['raison']}" for e in ecartees)
        return ToolResult.vide(
            NOM_RECOMMANDER,
            "Aucune formation publiée ne correspond à ce profil."
            + (f" Formations du domaine écartées : {raisons}." if raisons else ""),
        )
    donnees = {
        "profil_utilise": {c: profil.get(c) for c in (*orientation_service.CHAMPS_OBLIGATOIRES, "moyenne")},
        "recommandations": [_fiche_recommandation(ev) for ev in resultat.recommandations],
        "formations_ecartees": ecartees,
        "regles": orientation_service.VERSION_REGLES,
        "avertissement": "Une recommandation n'est pas une décision d'admission.",
    }
    sources = [_source_formation(ev.formation) for ev in resultat.recommandations]
    return ToolResult.ok(NOM_RECOMMANDER, donnees, sources)

# --- Déclarations --------------------------------------------------------------------


def _spec(nom, description, exemples, schema, workflows, handler) -> ToolSpec:
    return ToolSpec(
        nom=nom,
        description=description,
        exemples=exemples,
        schema_entree=schema,
        niveau=NiveauAction.LECTURE,
        roles_autorises=ROLES_CHAT,
        workflows=frozenset(workflows),
        timeout_s=TIMEOUT_LECTURE_S,
        handler=handler,
    )


OUTILS_LECTURE: tuple[ToolSpec, ...] = (
    _spec(
        NOM_LISTER,
        "Liste les formations publiées d'un établissement, d'un cycle ou d'un domaine (ex. informatique). "
        "À utiliser quand le candidat demande ce qui existe, sans viser une formation précise.",
        ("Quelles formations proposez-vous à l'ISB ?", "chnowa el formations elli 3andkom ?",
         "Quelles formations en informatique ?"),
        ArgsListeFormations,
        (WF_RAG, WF_ORIENTATION),
        _lister_formations,
    ),
    _spec(
        NOM_FORMATION,
        "Donne la fiche d'une formation précise : établissement, durée, modalités, langue, description, "
        "débouchés, spécialités. À utiliser pour présenter ou expliquer une formation.",
        ("Quels sont les débouchés du cycle ingénieur ?", "khabbarni 3al licence informatique"),
        ArgsFormation,
        (WF_RAG, WF_ORIENTATION, WF_ADMISSION),
        _consulter_formation,
    ),
    _spec(
        NOM_CONDITIONS,
        "Donne les conditions d'admission officielles en vigueur d'une formation (diplôme, moyenne, "
        "concours, dossier). À utiliser pour toute question sur l'accès, les prérequis ou les critères.",
        ("Quelle moyenne faut-il pour la licence ?", "chnowa chorout el inscription fil ingenieur ?"),
        ArgsFormation,
        (WF_RAG, WF_ORIENTATION, WF_ADMISSION),
        _consulter_conditions,
    ),
    _spec(
        NOM_TARIFS,
        "Donne les frais de scolarité officiels en vigueur d'une formation et ses modalités de paiement. "
        "À utiliser pour toute question sur le prix, les frais ou le paiement.",
        ("Combien coûte la prépa ?", "9adech el frais mta3 el ingenieur ?"),
        ArgsFormation,
        (WF_RAG, WF_ADMISSION),
        _consulter_tarifs,
    ),
    _spec(
        NOM_PASSERELLES,
        "Donne les passerelles publiées depuis une formation vers d'autres parcours. À utiliser quand le "
        "candidat veut changer de parcours ou demande des équivalences.",
        ("Puis-je passer de la licence au cycle ingénieur ?", "najjem nbaddel mel licence lel ingenieur ?"),
        ArgsFormation,
        (WF_RAG, WF_ORIENTATION),
        _consulter_passerelles,
    ),
    _spec(
        NOM_ETAT,
        "Indique ce que l'assistant a déjà retenu sur le candidat et les informations encore manquantes. "
        "À utiliser avant de poser une question de profil ou de recommander un parcours.",
        ("Qu'as-tu retenu sur moi ?", "chnowa 3rafet 3alaya ?"),
        ArgsAucun,
        (WF_PROFIL, WF_ORIENTATION, WF_ADMISSION, WF_SUIVI),
        _lire_etat_dossier,
    ),
        _spec(
        NOM_RECOMMANDER,
        "Recommande 2 à 3 formations publiées selon le profil du candidat (diplôme, niveau, domaine, "
        "objectif), avec les raisons et les prérequis. Demande l'information manquante si le profil "
        "est incomplet. À utiliser pour « quelle formation me conseilles-tu ? ».",
        ("Quelle formation me conseilles-tu ?", "tensa7ni b chnowa nakra ?", "aide-moi à choisir une formation"),
        ArgsAucun,
        (WF_ORIENTATION, WF_PROFIL),
        _recommander_formations,
    ),
)


def construire_registre(outils_autorises: frozenset[str] | set[str] | None = None) -> ToolRegistry:
    """Registre contenant les outils de lecture. Les outils d'écriture viendront avec SA-63.

    outils_autorises (SA-67) : seuls ces outils sont enregistrés ; un outil désactivé n'est
    donc ni proposé au LLM ni exécutable. None = tous les outils.
    """
    from app.agents.tools.demarches import OUTILS_DEMARCHES   # SA-76 (import tardif : évite un cycle)

    registre = ToolRegistry()
    for spec in (*OUTILS_LECTURE, *OUTILS_DEMARCHES):
        if outils_autorises is None or spec.nom in outils_autorises:
            registre.enregistrer(spec)
    return registre