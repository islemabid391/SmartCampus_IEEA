"""Router niveau 2 : mode d'exécution direct ou ReAct (architecture, révision 2, §5.4).

Le router niveau 1 (`router.route`) choisit le workflow métier. Celui-ci choisit
ensuite COMMENT l'exécuter :

- DIRECT : au plus un outil métier, le chemin rapide (comportement actuel) ;
- REACT  : boucle ReAct bornée (plusieurs outils de lecture enchaînés), réservée
  aux demandes complexes des workflows de consultation (orientation, RAG).

Fonction pure : aucune base de données, aucun appel LLM. Mêmes entrées, même sortie.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

from app.agents.router import RouteDecision, WorkflowId
from app.agents.selector.rules import (
    FORME_COMBIEN,
    MOTS_COMBIEN_ARABIZI,
    MOTS_ORIENTATION,
    MOTS_PASSERELLES,
    MOTS_TARIFS,
    PHRASES_ORIENTATION,
    normaliser,
)


class ModeExecution(StrEnum):
    DIRECT = "direct"
    REACT = "react"


# Workflows de consultation : seuls à pouvoir passer en ReAct.
# Admission et Suivi préparent des actions officielles : jamais de ReAct.
WORKFLOWS_REACT = frozenset({WorkflowId.ORIENTATION, WorkflowId.RAG})


# ----------------------------------------------------------------------------- besoins

# Un « besoin » est une information distincte demandée dans le message.
# Deux besoins ou plus = question composée = mode ReAct.

BESOIN_ORIENTATION = "orientation"
BESOIN_TARIFS = "tarifs"
BESOIN_ADMISSION = "admission"
BESOIN_PASSERELLES = "passerelles"
BESOIN_CATALOGUE = "catalogue"
BESOIN_DETAILS = "details_formation"

# ----------------------------------------------------------------------------- écriture arabe

# normaliser() ne garde que les lettres latines : les mots en écriture arabe sont lus à part
# (mots_arabes), puis comparés à ces listes. Formes écrites sans « ال », avec ة → ه.
ARABE_COMBIEN = {"قداش", "شحال"}
ARABE_TARIFS = {"سوم", "ثمن", "سعر", "فلوس", "معاليم", "تكلفه", "كلفه", "دفع"}
ARABE_DUREE = {"تدوم", "يدوم", "مده"}
ARABE_ADMISSION = {"شروط", "قبول", "ترشح", "ترشيح", "مناظره", "ندخل", "يلزمني", "تسجيل", "نسجل"}
ARABE_DETAILS = {"برنامج", "مواد", "افاق"}
ARABE_CATALOGUE = {"تكوينات", "اختصاصات", "شعب"}
ARABE_ORIENTATION = {"تنصحني", "نصحني", "نصيحه", "توجيه"}
ARABE_PASSERELLES = {"معادله"}

_RE_DIACRITIQUES_ARABES = re.compile(r"[\u064B-\u0652\u0640]")   # voyelles courtes, chadda, tatweel
_RE_MOT_ARABE = re.compile(r"[\u0621-\u064A]+")
_UNIFICATION_ARABE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})
_PREFIXES_ARABES = ("وال", "بال", "لل", "ال", "و", "ب")
_SUFFIXES_ARABES = ("ها", "هم", "ه")


def mots_arabes(question: str) -> set[str]:
    """Mots en écriture arabe du message, avec leurs formes sans préfixe (ال, و, ب) ni suffixe (ها)."""
    texte = _RE_DIACRITIQUES_ARABES.sub("", question or "")
    mots: set[str] = set()
    for mot in _RE_MOT_ARABE.findall(texte):
        mot = mot.translate(_UNIFICATION_ARABE)
        formes = {mot}
        for prefixe in _PREFIXES_ARABES:
            if mot.startswith(prefixe) and len(mot) - len(prefixe) >= 2:
                formes.add(mot[len(prefixe):])
        for forme in list(formes):
            for suffixe in _SUFFIXES_ARABES:
                if forme.endswith(suffixe) and len(forme) - len(suffixe) >= 3:
                    formes.add(forme[: -len(suffixe)])
        mots |= formes
    return mots


# ----------------------------------------------------------------------------- mots-clés

# « bac » et « moyenne » décrivent souvent le profil (« j'ai un bac info avec 14 ») :
# ils ne comptent pas comme une demande de conditions d'admission.
MOTS_BESOIN_ADMISSION = {
    "admission", "admis", "admissible", "conditions", "condition",
    "chorout", "concours", "inscription", "inscrire", "prerequis",
    "candidature", "candidater",
    # Tunisien : « kifech nod5el » (comment entrer), « chnowa lezmni » (que me faut-il).
    "nod5el", "nodkhel", "nod5ol", "lezmni", "lazemni", "yelzemni",
} | ARABE_ADMISSION

# « inscription » seul est ambigu : « frais d'inscription » parle du prix, pas des conditions.
MOTS_ADMISSION_AMBIGUS = {"inscription", "inscrire", "تسجيل", "نسجل"}

MOTS_BESOIN_TARIFS = MOTS_TARIFS | {"coute", "coutent", "couter", "payer", "montant"}

# « Combien » (9adech, ch7al, قداش...) n'est pas toujours un prix : « ch7al tdoum » = combien de temps.
MOTS_COMBIEN = MOTS_COMBIEN_ARABIZI | {FORME_COMBIEN} | ARABE_COMBIEN
MOTS_TARIFS_EXPLICITES = (MOTS_BESOIN_TARIFS - MOTS_COMBIEN) | ARABE_TARIFS
MOTS_DUREE = {"dure", "durent", "duree", "tdoum", "tedoum", "yedoum"} | ARABE_DUREE

# Pluriels et verbes de liste : « quelles formations ? », « vous proposez quoi ? ».
# Le singulier « formation » désigne souvent la formation dont on parle : pas un besoin.
MOTS_BESOIN_CATALOGUE = {
    "formations", "filieres", "specialites", "proposez", "offrez",
} | ARABE_CATALOGUE

MOTS_BESOIN_DETAILS = {
    "programme", "programmes", "matieres", "modules",
    "debouches", "debouche", "metiers",
} | MOTS_DUREE | ARABE_DETAILS

PHRASES_BESOIN_ORIENTATION = PHRASES_ORIENTATION + (
    "que je peux faire", "qu est ce que je peux faire", "quoi faire",
    "je peux faire quoi", "chnowa najem", "chnoua najem", "chnowa nakra",
)


def detecter_besoins(question: str) -> frozenset[str]:
    """Liste les informations distinctes demandées dans le message (règles, sans LLM)."""
    texte = normaliser(question or "")
    tokens = set(texte.split()) | mots_arabes(question)
    besoins: set[str] = set()

    if (tokens & (MOTS_ORIENTATION | ARABE_ORIENTATION)
            or any(p in texte for p in PHRASES_BESOIN_ORIENTATION)):
        besoins.add(BESOIN_ORIENTATION)
    tarif_explicite = bool(tokens & MOTS_TARIFS_EXPLICITES)
    combien_duree = bool(tokens & MOTS_COMBIEN) and bool(tokens & MOTS_DUREE)
    if tarif_explicite or (tokens & MOTS_COMBIEN and not combien_duree):
        besoins.add(BESOIN_TARIFS)

    mots_admission = tokens & MOTS_BESOIN_ADMISSION
    seulement_ambigus = mots_admission <= MOTS_ADMISSION_AMBIGUS
    if mots_admission and not (seulement_ambigus and tarif_explicite):
        besoins.add(BESOIN_ADMISSION)
    if (tokens & (MOTS_PASSERELLES | ARABE_PASSERELLES)
            or "changer de filiere" in texte or "passer de" in texte):
        besoins.add(BESOIN_PASSERELLES)
    if tokens & MOTS_BESOIN_CATALOGUE:
        besoins.add(BESOIN_CATALOGUE)
    if tokens & MOTS_BESOIN_DETAILS:
        besoins.add(BESOIN_DETAILS)

    return frozenset(besoins)


# ----------------------------------------------------------------------------- décision

@dataclass(frozen=True)
class ModeDecision:
    """Résultat du router niveau 2."""

    mode: ModeExecution
    raison: str
    besoins: frozenset[str] = field(default_factory=frozenset)


def choisir_mode(
    decision: RouteDecision,
    question: str,
    rag_insuffisant: bool = False,
    react_actif: bool = True,
    besoins: frozenset[str] | None = None,
) -> ModeDecision:
    """Choisit le mode d'exécution du workflow retenu par le router niveau 1.

    rag_insuffisant : le mode direct n'a rien trouvé de fiable (escalade unique en ReAct).
    react_actif     : interrupteur de configuration (dégradation gracieuse).
    besoins         : besoins déjà détectés (mots-clés + LLM en secours, agents/besoins.py) ;
                      None = détection par mots-clés seulement.
    """
    if besoins is None:
        besoins = detecter_besoins(question)

    if not react_actif:
        return ModeDecision(ModeExecution.DIRECT, "react_desactive", besoins)

    if decision.workflow not in WORKFLOWS_REACT:
        return ModeDecision(ModeExecution.DIRECT, "workflow_sans_react", besoins)

    # Dans le workflow orientation, la recommandation est toujours un besoin,
    # même si le message ne contient pas le mot (« j'ai un bac info, et le prix ? »).
    if decision.workflow is WorkflowId.ORIENTATION:
        besoins = besoins | {BESOIN_ORIENTATION}

    if rag_insuffisant:
        return ModeDecision(ModeExecution.REACT, "rag_insuffisant", besoins)

    if len(besoins) >= 2:
        return ModeDecision(ModeExecution.REACT, "question_composee", besoins)

    return ModeDecision(ModeExecution.DIRECT, "besoin_unique", besoins)