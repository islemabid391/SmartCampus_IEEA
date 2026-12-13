"""Orientation personnalisée (SA-66) : profil requis, prérequis et recommandations expliquées.

Tout est calculé en Python, sans LLM (voir ARCHITECTURE_AGENTIQUE_COMPLET.md, §6.2 et §13.3) :
- le profil minimal à connaître (diplôme, niveau, domaine, objectif) et la question suivante ;
- la comparaison du profil aux prérequis publiés (`ConditionAdmission`) ;
- le score de chaque formation publiée et ses raisons, en phrases courtes.

Le LLM ne fait qu'expliquer le résultat : il ne peut ni modifier un score ni ajouter une
formation. Une recommandation n'est jamais une décision d'admission.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalogue import ConditionAdmission, Etablissement, Formation
from app.services import catalogue_service

VERSION_REGLES = "orientation-v1"

# --- 1. Informations à demander --------------------------------------------------------

# Ordre = ordre des questions. La moyenne n'est pas obligatoire : si elle manque, les
# conditions de moyenne sont signalées « à vérifier » au lieu d'écarter la formation.
CHAMPS_OBLIGATOIRES = ["niveau_scolaire", "section_bac", "centres_interet", "objectif_professionnel"]

LIBELLES = {
    "niveau_scolaire": "niveau d'études actuel",
    "section_bac": "diplôme (section du baccalauréat)",
    "centres_interet": "domaine qui vous intéresse",
    "objectif_professionnel": "objectif (diplôme ou métier visé)",
    "moyenne": "moyenne au baccalauréat",
}

QUESTIONS = {
    "niveau_scolaire": "Quel est votre niveau d'études actuel (terminale, bac obtenu, bac+2, licence...) ?",
    "section_bac": "Quelle est la section de votre baccalauréat (mathématiques, sciences expérimentales, "
                   "techniques, informatique, économie et gestion...) ?",
    "centres_interet": "Quel domaine vous intéresse (informatique, génie civil, business, architecture...) ?",
    "objectif_professionnel": "Quel est votre objectif : une licence, le cycle ingénieur, un mastère, "
                              "ou un métier en particulier ?",
}


def _vide(valeur: Any) -> bool:
    return valeur is None or (isinstance(valeur, (str, list)) and not valeur)


def champs_manquants(profil: dict | None) -> list[str]:
    """Champs obligatoires encore inconnus, dans l'ordre où les demander."""
    profil = profil or {}
    return [c for c in CHAMPS_OBLIGATOIRES if _vide(profil.get(c))]


def prochaine_question(profil: dict | None) -> str | None:
    """Question à poser pour compléter le profil, ou None s'il est complet."""
    manquants = champs_manquants(profil)
    return QUESTIONS[manquants[0]] if manquants else None




def fusionner_profils(*profils: dict | None) -> dict:
    """Le dernier profil l'emporte champ par champ (ex. la conversation complète le compte)."""
    fusion: dict = {}
    for profil in profils:
        for champ, valeur in (profil or {}).items():
            if not _vide(valeur):
                fusion[champ] = valeur
    return fusion


# --- 2. Niveaux d'études ---------------------------------------------------------------

def niveau_en_annees(texte: str | None) -> int | None:
    """« Terminale » ou « Bac » → 0, « Bac+2 » / prépa → 2, « Bac+3 » / licence → 3, mastère → 5."""
    t = catalogue_service.normaliser(texte or "")
    if not t:
        return None
    if m := re.search(r"\bbac\s*(\d)\b", t):            # « bac+2 » normalisé en « bac 2 »
        return int(m.group(1))
    if re.search(r"\b(master|mastere|ingenieur diplome)\b", t):
        return 5
    if re.search(r"\b(licence|licencie)\b", t):
        return 3
    if re.search(r"\b(prepa|preparatoire)\b", t):
        return 2
    if re.search(r"\b(terminale|bac|bachelier|baccalaureat)\b", t):
        return 0
    return None


# Niveaux d'entrée habituels de chaque cycle (années après le bac) : (minimum, maximum).
# Ingénieur : après une prépa (bac+2) ou une licence (bac+3). Mastère : après une licence.
NIVEAU_ENTREE = {"licence": (0, 1), "prepa": (0, 0), "ingenieur": (2, 3), "autre": (3, 4)}
MOTS_OBJECTIF_IGNORES = {"cycle", "diplome", "formation", "etudes", "faire", "devenir"}

OBJECTIFS_CYCLE = {
    "licence": ("licence",),
    "prepa": ("ingenieur", "ingenierie", "prepa", "preparatoire"),
    "ingenieur": ("ingenieur", "ingenierie"),
    "autre": ("master", "mastere"),
}

# Mots-clés d'une section du bac, tels qu'ils apparaissent dans les conditions publiées.
SECTIONS = {
    "math": ("math", "mathematiques", "scientifique"),
    "experimental": ("experimentales", "experimental", "scientifique"),
    "technique": ("techniques", "technique"),
    "informatique": ("informatique",),
    "economie": ("economie", "gestion"),
    "lettres": ("lettres",),
    "sport": ("sport",),
}
_TOUTES_SECTIONS = re.compile(r"toutes?\s+(les\s+)?sections|tout\s+bac")
# La condition est une liste de sections seulement si elle le dit (« sections ... », « bac scientifique »).
_LISTE_DE_SECTIONS = re.compile(r"\bsections?\b|\bscientifique\b|\btechnique\b")


def _section(section_bac: str | None) -> str | None:
    t = catalogue_service.normaliser(section_bac or "")
    for cle, mots in SECTIONS.items():
        if any(re.search(rf"\b{m}", t) for m in mots[:2]):
            return cle
    return None


# --- 3. Comparaison aux prérequis et score ----------------------------------------------

POIDS = {"domaine": 50, "niveau": 25, "objectif": 25}   # total 100
PENALITE_A_VERIFIER = 10


@dataclass
class Evaluation:
    formation: Formation
    etablissement: Etablissement
    score: int = 0
    raisons: list[str] = field(default_factory=list)          # pourquoi elle est proposée
    prerequis: list[str] = field(default_factory=list)        # ce qui est exigé (concours, dossier...)
    a_verifier: list[str] = field(default_factory=list)       # prérequis non vérifiables avec le profil
    exclusion: str | None = None                              # prérequis non satisfait


def _court(texte: str | None, limite: int = 160) -> str:
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= limite else texte[:limite].rsplit(" ", 1)[0] + "…"


def _en_vigueur(condition: ConditionAdmission, aujourd_hui: date) -> bool:
    return ((condition.valide_du is None or condition.valide_du <= aujourd_hui)
            and (condition.valide_au is None or condition.valide_au >= aujourd_hui))


def _conditions(db: Session, formation_ids: list[int]) -> dict[int, list[ConditionAdmission]]:
    aujourd_hui = date.today()
    resultat: dict[int, list[ConditionAdmission]] = {}
    for c in db.scalars(select(ConditionAdmission).where(
            ConditionAdmission.formation_id.in_(formation_ids),
            ConditionAdmission.statut_publication == "publie")):
        if _en_vigueur(c, aujourd_hui):
            resultat.setdefault(c.formation_id, []).append(c)
    return resultat


def _verifier_prerequis(ev: Evaluation, conditions: list[ConditionAdmission], profil: dict,
                        niveau: int | None) -> None:
    section = _section(profil.get("section_bac"))
    moyenne = profil.get("moyenne")
    for c in conditions:
        texte = catalogue_service.normaliser(f"{c.niveau_requis or ''} {c.description or ''}")
        if c.type == "moyenne" and c.valeur_min is not None:
            minimum = float(c.valeur_min)
            if moyenne is None:
                ev.a_verifier.append(f"moyenne minimale de {minimum:g}/20 (votre moyenne n'est pas connue)")
            elif moyenne < minimum:
                ev.exclusion = f"moyenne minimale de {minimum:g}/20 exigée (vous avez {moyenne:g})"
            else:
                ev.raisons.append(f"votre moyenne ({moyenne:g}) atteint le minimum de {minimum:g}")
        elif c.type == "diplome":
            # sections citées par la condition (« sections Mathématiques, Sciences... »)
            citees = {cle for cle, mots in SECTIONS.items() if any(re.search(rf"\b{m}", texte) for m in mots)}
            liste = citees and _LISTE_DE_SECTIONS.search(texte) and not _TOUTES_SECTIONS.search(texte)
            if liste and niveau == 0:
                if section is None:
                    ev.a_verifier.append("section du baccalauréat acceptée")
                elif section in citees:
                    ev.raisons.append("votre section du bac fait partie des sections acceptées")
                else:
                    ev.exclusion = f"section du bac non acceptée (condition publiée : « {_court(c.description)} »)"
            if c.niveau_requis:
                ev.prerequis.append(f"diplôme requis : {c.niveau_requis}")
        elif c.type in ("concours", "dossier"):
            ev.prerequis.append(_court(c.description) or c.type)


def _evaluer(formation: Formation, etab: Etablissement, profil: dict, mots_domaine: list[set[str]],
             niveau: int | None, conditions: list[ConditionAdmission]) -> Evaluation:
    ev = Evaluation(formation, etab)

    # domaine (50) : dans le nom de la formation = fort ; seulement dans la description = moyen
    nom = catalogue_service._mots_du_texte(f"{formation.nom} {formation.cycle}")
    reste = catalogue_service._mots_du_texte(f"{formation.description or ''} {formation.debouches or ''}")
    if any(v & nom for v in mots_domaine):
        ev.score += POIDS["domaine"]
        ev.raisons.append("le domaine qui vous intéresse est au cœur de la formation")
    elif any(v & reste for v in mots_domaine):
        ev.score += POIDS["domaine"] // 2
        ev.raisons.append("la formation aborde le domaine qui vous intéresse")

    # niveau (25) : la formation doit être accessible depuis le niveau du candidat
    minimum, maximum = NIVEAU_ENTREE.get(formation.cycle, (0, 0))
    if niveau is not None:
        if niveau < minimum:
            ev.exclusion = f"accessible à partir de bac+{minimum} (votre niveau : bac+{niveau})"
        elif minimum <= niveau <= maximum:
            ev.score += POIDS["niveau"]
            ev.raisons.append("elle correspond à votre niveau d'études actuel")
        elif formation.cycle == "prepa" or niveau > maximum + 1:
            ev.exclusion = "formation prévue pour un niveau d'études inférieur au vôtre"
        else:
            ev.score += POIDS["niveau"] // 3

    # objectif (25) : diplôme visé (licence, ingénieur, mastère) ou mots du métier visé
    objectif = catalogue_service.normaliser(profil.get("objectif_professionnel") or "")
    if objectif:
        if any(m in objectif for m in OBJECTIFS_CYCLE.get(formation.cycle, ())):
            ev.score += POIDS["objectif"]
            if formation.cycle == "prepa":
                ev.raisons.append("le cycle préparatoire mène au cycle ingénieur que vous visez")
            else:
                ev.raisons.append("elle mène au diplôme que vous visez")
        elif any(v & reste for v in catalogue_service._mots_domaine(objectif)
                 if not v & MOTS_OBJECTIF_IGNORES):
            ev.score += POIDS["objectif"] // 2
            ev.raisons.append("ses débouchés correspondent à votre objectif")

    _verifier_prerequis(ev, conditions, profil, niveau)
    ev.score = max(0, ev.score - PENALITE_A_VERIFIER * len(ev.a_verifier))
    return ev


def compatibilite(score: int) -> str:
    return "forte" if score >= 70 else "moyenne" if score >= 45 else "faible"


@dataclass
class ResultatOrientation:
    complet: bool
    champs_manquants: list[str]
    question: str | None = None
    recommandations: list[Evaluation] = field(default_factory=list)
    ecartees: list[Evaluation] = field(default_factory=list)


def recommander(db: Session, profil: dict, limite: int = 3) -> ResultatOrientation:
    """Recommandations à partir du profil ; demande d'abord ce qui manque."""
    manquants = champs_manquants(profil)
    if manquants:
        return ResultatOrientation(False, manquants, QUESTIONS[manquants[0]])

    domaine = " ".join(profil["centres_interet"]) if isinstance(profil["centres_interet"], list) \
        else str(profil["centres_interet"])
    mots_domaine = catalogue_service._mots_domaine(domaine)
    niveau = niveau_en_annees(profil.get("niveau_scolaire"))
    formations = catalogue_service.lister_formations_publiees(db, limite=catalogue_service.LIMITE_CATALOGUE_RECHERCHE)
    conditions = _conditions(db, [f.id for f, _ in formations])

    retenues, ecartees = [], []
    for f, e in formations:
        ev = _evaluer(f, e, profil, mots_domaine, niveau, conditions.get(f.id, []))
        domaine_ok = any(r.startswith(("le domaine", "la formation aborde")) for r in ev.raisons)
        if not domaine_ok:
            continue                                   # hors du domaine demandé : ni proposée ni écartée
        (ecartees if ev.exclusion else retenues).append(ev)
    retenues.sort(key=lambda ev: (-ev.score, ev.formation.nom))
    return ResultatOrientation(True, [], None, retenues[:limite], ecartees[:limite])