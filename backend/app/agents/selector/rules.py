
import re
import unicodedata

from app.agents.selector.schemas import ToolPlan


# « Combien » en arabizi s'écrit de beaucoup de façons, souvent collé à un préfixe
# (b = « à », w = « et », l = « pour ») ou à un suffixe (ha = « la », hom = « les ») :
# 9adech, 9adach, 9addech, 9adeh, qadech, kadech, ch7al, chhal, b9adeha, ch7alhom...
# Plutôt que de lister toutes les combinaisons, on reconnaît la racine par un motif,
# puis on remplace le mot par une forme unique : « 9adech ».
_RE_COMBIEN_ARABIZI = re.compile(
    r"(?:b|w|l|bi|bel|wel)?"
    r"(?:[9qk]a?dd?[ae]?(?:ch|sh|h)|ch7[ae]l|chh[ae]l)"
    r"(?:a|ha|hom|hm|ou|u)?"
)
FORME_COMBIEN = "9adech"


def canoniser_arabizi(texte: str) -> str:
    """Remplace chaque graphie arabizi de « combien » par « 9adech » (texte déjà normalisé)."""
    return " ".join(
        FORME_COMBIEN if _RE_COMBIEN_ARABIZI.fullmatch(mot) else mot
        for mot in texte.split()
    )


def normaliser(texte: str) -> str:
    texte = unicodedata.normalize("NFKD", texte.lower())
    texte = "".join(
        c for c in texte
        if not unicodedata.combining(c)
    )
    return canoniser_arabizi(" ".join(re.findall(r"[a-z0-9]+", texte)))


# Abréviations et graphies courantes des salutations (SMS, arabizi). Elles ne sont
# reconnues que si le message entier est une salutation : « bj » seul, jamais au
# milieu d'une phrase. Les fautes de frappe imprévues (« bobjour ») restent
# confiées au LLM, dont le prompt demande de les corriger.
SALUTATIONS_ABREGEES = {
    "bjr", "bnjr", "bj", "bjour", "bonjr",
    "bsr", "bnsr", "bsoir",
    "slt", "cc", "coucou", "hi", "hey",
    "slm", "salem", "asslema", "3aslema", "aslama",
    "ahlan", "ahlen", "marhba",
}

SALUTATIONS = {
    "bonjour",
    "bonsoir",
    "salut",
    "hello",
    "salam",
    "aslema",
    "ahla",
} | SALUTATIONS_ABREGEES
# « Combien » en tunisien / arabizi, avec ses graphies courantes (9 = ق, 7 = ح).
MOTS_COMBIEN_ARABIZI = {
    "9adech", "9adach", "9addech", "9adeh", "9adah", "9adesh",
    "qadech", "kadech", "ch7al", "ch7el", "chhal",
}

MOTS_TARIFS = {
    "tarif", "tarifs", "prix", "cout", "frais",
    "paiement", "flous",
} | MOTS_COMBIEN_ARABIZI

MOTS_ADMISSION = {
    "admission", "admis", "inscription",
    "conditions", "chorout", "moyenne",
    "bac", "concours",
}

MOTS_PASSERELLES = {
    "passerelle", "passerelles", "equivalence",
    "equivalences",
}

MOTS_FORMATIONS = {
    "formation", "formations", "filiere",
    "filieres", "specialite", "specialites",
}
# Demande de recommandation personnalisée (SA-66).
MOTS_ORIENTATION = {
    "conseille", "conseilles", "conseiller", "conseil", "recommande", "recommandes",
    "recommander", "recommandation", "oriente", "orienter", "orientation",
    "tensa7ni", "tensahni", "nensa7ni", "trecommendi",
}
PHRASES_ORIENTATION = (
    "quelle formation me convient", "quel parcours choisir", "aide moi a choisir",
    "je ne sais pas quoi choisir", "quoi choisir", "chnowa nakra", "chnoua nakra",
)
# Filtres du catalogue reconnus sans LLM (SA-65).
ETABLISSEMENTS = {"iit", "isb", "isa"}

CYCLES = {
    "licence": "licence", "licences": "licence",
    "prepa": "prepa", "preparatoire": "prepa", "preparatoires": "prepa",
    "ingenieur": "ingenieur", "ingenieurs": "ingenieur", "ingenierie": "ingenieur",
    "master": "autre", "masters": "autre", "mastere": "autre", "masteres": "autre",
}

# Mots courants d'une demande de catalogue, sans information de domaine.
MOTS_CATALOGUE_NEUTRES = {
    "proposez", "propose", "proposes", "offrez", "offre", "avez", "disponible",
    "disponibles", "existe", "existent", "liste", "lister", "toutes", "tous",
    "votre", "vos", "chez", "ecole", "institut", "cycle", "cycles", "elli", "3andkom",
    "andkom", "fama", "chniya", "ama", "ou", "a", "i",
}

# Mots sans valeur suffisante pour identifier une formation.

MOTS_VIDES = {
    "je", "veux", "voudrais", "souhaite",
    "savoir", "connaitre", "connais",
    "avoir", "voir", "donner", "donne",
    "moi", "svp", "stp", "sil", "vous", "plait",
    "quel", "quelle", "quels", "quelles",
    "est", "ce", "que", "sont", "le", "la", "les",
    "un", "une", "des", "du", "de", "d", "au", "aux",
    "pour", "en", "dans", "sur", "et", "a", "depuis",
    "combien", "comment", "quand",
    "mta3", "ta3", "chniya", "chnowa",
    "el", "fil", "l",
    "possible", "possibles",
    "changer", "change", "passer",
    "filiere", "filieres", "parcours",
}


MOTS_INTENTION = (
    MOTS_TARIFS
    | MOTS_ADMISSION
    | MOTS_PASSERELLES
    | MOTS_FORMATIONS
)


def contient_mot(texte: str, mots: set[str]) -> bool:
    tokens = set(texte.split())
    return bool(tokens & mots)


def contient_precision_formation(texte: str, mots_intention: set[str]) -> bool:
    """
    Détecte si la question contient des termes supplémentaires
    susceptibles de désigner une formation.

    La fonction ne cherche pas à identifier elle-même la formation :
    cette extraction sera confiée au LLM.
    """
    tokens = set(texte.split())
    tokens_significatifs = tokens - mots_intention - MOTS_VIDES

    return bool(tokens_significatifs)


def plan_clarification(raison: str, question: str) -> ToolPlan:
    return ToolPlan(
        decision="clarification",
        raison=raison,
        question_clarification=question,
    )


def selection_par_regles(question: str) -> ToolPlan | None:
    """
    Applique les règles déterministes lorsque la décision est fiable.

    None signifie que le LLM doit analyser la demande.
    """

    texte = normaliser(question)

    if not texte:
        return None

    # 1. Salutation simple
    if texte in SALUTATIONS:
        return ToolPlan(
            decision="aucun",
            raison="Salutation simple.",
        )

    # 2. Recommandation personnalisée (SA-66) : l'outil compare le profil aux
    #    prérequis, ou renvoie la question à poser si le profil est incomplet.
    if contient_mot(texte, MOTS_ORIENTATION) or any(p in texte for p in PHRASES_ORIENTATION):
        return ToolPlan(
            decision="outil",
            outil="recommander_formations",
            arguments={},
            raison="Demande de recommandation personnalisée.",
        )

    # 3. Tarifs
    if contient_mot(texte, MOTS_TARIFS):
        if contient_precision_formation(texte, MOTS_TARIFS):
            return None

        return plan_clarification(
            "Intention tarif détectée, formation non précisée.",
            "Pour quelle formation souhaitez-vous connaître les tarifs ?",
        )

    # 3. Conditions d'admission
    if contient_mot(texte, MOTS_ADMISSION):
        if contient_precision_formation(texte, MOTS_ADMISSION):
            return None

        return plan_clarification(
            "Intention admission détectée, formation non précisée.",
            "Pour quelle formation souhaitez-vous connaître les conditions d'admission ?",
        )

    # 4. Passerelles et équivalences
    demande_passerelle = (
        contient_mot(texte, MOTS_PASSERELLES)
        or "changer de filiere" in texte
        or "changer de parcours" in texte
        or bool(re.search(r"\bpasser de\b", texte))
    )

    if demande_passerelle:
        if contient_precision_formation(texte, MOTS_PASSERELLES):
            return None

        return plan_clarification(
            "Intention de passerelle détectée, formation d'origine non précisée.",
            "Depuis quelle formation souhaitez-vous connaître les passerelles possibles ?",
        )

    # 5. Catalogue général : établissement et cycle reconnus ici ; un domaine
    #    (informatique, gestion...) est laissé au LLM, qui remplit « recherche ».
    if contient_mot(texte, MOTS_FORMATIONS):
        tokens = texte.split()
        arguments = {}
        etablissement = next((t for t in tokens if t in ETABLISSEMENTS), None)
        cycle = next((CYCLES[t] for t in tokens if t in CYCLES), None)
        if etablissement:
            arguments["etablissement"] = etablissement.upper()
        if cycle:
            arguments["cycle"] = cycle
        reste = (set(tokens) - MOTS_FORMATIONS - MOTS_VIDES - MOTS_CATALOGUE_NEUTRES
                 - ETABLISSEMENTS - set(CYCLES))
        if reste:
            return None
        return ToolPlan(
            decision="outil",
            outil="lister_formations",
            arguments=arguments,
            raison="Demande explicite du catalogue des formations.",
        )
        
    # 6. Demande non reconnue : délégation au LLM
    return None
