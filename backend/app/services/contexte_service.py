"""Contexte officiel donné au LLM à chaque question (première version du RAG).

Le catalogue (données scrapées des sites IIT, ISB, ISA, chargées par `scripts/seed.py --source real`)
est petit : on peut donc toujours envoyer au modèle la LISTE COMPLÈTE des formations publiées,
ce qui l'empêche d'inventer une formation dans le mauvais établissement.
Pour les formations dont parle l'étudiant, on ajoute les DÉTAILS (description, débouchés,
conditions d'admission, tarifs en vigueur).

Le futur RAG (recherche vectorielle dans les documents) pourra remplacer ou compléter
`construire_contexte_officiel` sans rien changer d'autre : il suffit de renvoyer du texte.
"""

import re
import unicodedata
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalogue import (
    ConditionAdmission,
    Etablissement,
    Formation,
    Passerelle,
    Tarif,
)
from app.services.recherche_service import PassageTrouve

PUBLIE = "publie"
MAX_FORMATIONS_DETAILLEES = 3
MAX_CARACTERES_TEXTE = 350  # par description / débouchés, pour garder des réponses rapides

LIBELLES_CYCLE = {
    "licence": "Licence",
    "prepa": "Cycle préparatoire",
    "ingenieur": "Cycle ingénieur",
    "autre": "Autre (mastère, cursus spécifique)",
}

# mots fréquents (français, tunisien, Arabizi) -> mots présents dans le catalogue
SYNONYMES = {
    "info": "informatique",
    "informatik": "informatique",
    "programmation": "informatique",
    "developpement": "informatique",
    "dev": "informatique",
    "code": "informatique",
    "ordinateur": "informatique",
    "archi": "architecture",
    "architect": "architecture",
    "gestion": "business",
    "commerce": "business",
    "management": "business",
    "compta": "comptabilite",
    "prepa": "preparatoire",
    "ingenieurie": "ingenieur",
    "ingenierie": "ingenieur",
    "energie": "energies",
    "meca": "mecanique",
    "batiment": "civil",
    "chimie": "procedes",
}

MOTS_VIDES = {
    "avec", "dans", "pour", "plus", "moins", "quels", "quelle", "quelles", "quel", "sont",
    "est-ce", "bonjour", "salut", "merci", "veux", "voudrais", "aimerais", "etudier",
    "formation", "formations", "faire", "comment", "combien", "chnowa", "nheb", "n7eb",
    "nakra", "na9ra", "aandi", "3andi", "fama", "kifech", "bech", "cette", "votre", "notre",
    "fil", "chnoua", "chnouwa", "chnua", "ech", "mta", "mta3", "kadech", "9adech", "qadech",
    "les", "des", "une", "est", "que", "qui", "quoi", "sur", "par", "aux", "ces", "mes",
}


def _normaliser(texte: str) -> str:
    """Minuscules, sans accents."""
    texte = unicodedata.normalize("NFKD", texte or "")
    return "".join(c for c in texte if not unicodedata.combining(c)).lower()


def _mots_cles(texte: str) -> set[str]:
    mots = set()
    for mot in re.findall(r"[a-z0-9]+", _normaliser(texte)):
        if len(mot) < 3 or mot in MOTS_VIDES:
            continue
        mots.add(SYNONYMES.get(mot, mot))
    return mots


def _raccourcir(texte: str | None) -> str:
    texte = " ".join((texte or "").split())
    if len(texte) <= MAX_CARACTERES_TEXTE:
        return texte
    return texte[:MAX_CARACTERES_TEXTE].rsplit(" ", 1)[0] + "…"


def _en_vigueur(element, aujourd_hui: date) -> bool:
    """Publié et valable aujourd'hui (les dates absentes ne limitent pas)."""
    if element.statut_publication != PUBLIE:
        return False
    if element.valide_du and element.valide_du > aujourd_hui:
        return False
    if element.valide_au and element.valide_au < aujourd_hui:
        return False
    return True


def _mots_du_texte(texte: str) -> set[str]:
    """Mots entiers d'un texte, sans accents ni « s » final (informatiques -> informatique)."""
    return {m.rstrip("s") for m in re.findall(r"[a-z0-9]+", _normaliser(texte))}


def _score(formation: Formation, mots: set[str]) -> int:
    """Mots de l'étudiant retrouvés EN ENTIER dans la formation (le nom compte double).

    On compare des mots entiers : « fil » (tunisien) ne doit pas correspondre à « filières ».
    """
    nom = _mots_du_texte(f"{formation.nom} {formation.cycle}")
    reste = _mots_du_texte(f"{formation.description or ''} {formation.debouches or ''}")
    score = 0
    for mot in mots:
        mot = mot.rstrip("s")
        if mot in nom:
            score += 2
        elif mot in reste:
            score += 1
    return score


def _details(db: Session, formation: Formation, etablissement: Etablissement, aujourd_hui: date) -> str:
    lignes = [f"### {formation.nom} ({etablissement.code})"]
    if formation.duree_annees:
        lignes.append(f"- Durée : {formation.duree_annees} an(s)")
    if formation.modalites:
        lignes.append(f"- Modalités : {formation.modalites}")
    if formation.langue:
        lignes.append(f"- Langue d'enseignement : {formation.langue}")
    if formation.description:
        lignes.append(f"- Description : {_raccourcir(formation.description)}")
    if formation.debouches:
        lignes.append(f"- Débouchés : {_raccourcir(formation.debouches)}")

    conditions = db.scalars(
        select(ConditionAdmission).where(ConditionAdmission.formation_id == formation.id)
    ).all()
    for c in conditions:
        if not _en_vigueur(c, aujourd_hui):
            continue
        texte = c.description or ""
        if c.niveau_requis:
            texte += f" (niveau requis : {c.niveau_requis})"
        if c.valeur_min is not None:
            texte += f" (minimum : {c.valeur_min})"
        lignes.append(f"- Condition d'admission ({c.type}) : {_raccourcir(texte)}")

    if not any(_en_vigueur(c, aujourd_hui) for c in conditions):
        lignes.append("- Conditions d'admission : NON DISPONIBLES dans les données officielles")

    tarifs = [
        t for t in db.scalars(select(Tarif).where(Tarif.formation_id == formation.id)).all()
        if _en_vigueur(t, aujourd_hui)
    ]
    for t in tarifs:
        texte = f"{t.frais_scolarite} {t.devise}"
        if t.modalites_paiement:
            texte += f" ; paiement : {_raccourcir(t.modalites_paiement)}"
        lignes.append(f"- Frais de scolarité : {texte}")
    if not tarifs:
        # écrit noir sur blanc pour que le modèle ne prenne pas le prix d'une autre formation
        lignes.append("- Frais de scolarité : NON DISPONIBLES dans les données officielles")

    passerelles = db.scalars(select(Passerelle).where(Passerelle.formation_id == formation.id)).all()
    for p in passerelles:
        if p.statut_publication == PUBLIE:
            suite = f" ({_raccourcir(p.conditions)})" if p.conditions else ""
            lignes.append(f"- Passerelle vers : {p.formation_cible}{suite}")

    if formation.source_url:
        lignes.append(f"- Source : {formation.source_url}")
    return "\n".join(lignes)


def construire_contexte_officiel(
    db: Session, question: str, messages_precedents: list[str] | None = None
) -> str:
    """Texte à placer dans le bloc « CONTEXTE OFFICIEL » du prompt système.

    `messages_precedents` : derniers messages de l'étudiant, pour comprendre une question
    de suivi courte (« et elle dure combien de temps ? »).
    Renvoie une chaîne vide si le catalogue est vide.
    """
    aujourd_hui = date.today()
    lignes_etab = db.execute(
        select(Formation, Etablissement)
        .join(Etablissement, Formation.etablissement_id == Etablissement.id)
        .where(Formation.statut_publication == PUBLIE)
        .order_by(Etablissement.code, Formation.cycle, Formation.nom)
    ).all()
    if not lignes_etab:
        return ""

    # 1. liste complète : quelles formations existent dans quel établissement
    parties = [
        "## Liste complète des formations publiées (aucune autre formation n'existe)",
    ]
    etablissement_courant = None
    for formation, etab in lignes_etab:
        if etab.code != etablissement_courant:
            etablissement_courant = etab.code
            parties.append(f"{etab.code} – {etab.nom} :")
        cycle = LIBELLES_CYCLE.get(formation.cycle, formation.cycle)
        parties.append(f"- {formation.nom} [{cycle}]")

    # 2. détails des formations qui correspondent à la demande
    texte_recherche = " ".join([question, *(messages_precedents or [])])
    mots = _mots_cles(texte_recherche)
    # établissement cité (« fil ISB ») : on ne détaille que ses formations
    codes = {e.code.lower() for _, e in lignes_etab}
    etablissements_cites = mots & codes
    mots = mots - codes
    candidates = [
        (f, e) for f, e in lignes_etab
        if not etablissements_cites or e.code.lower() in etablissements_cites
    ]
    scores = [(_score(f, mots), f, e) for f, e in candidates]
    meilleur = max((s for s, _, _ in scores), default=0)
    # on écarte les correspondances faibles (un seul mot commun dans la description)
    retenues = [
        (f, e) for s, f, e in sorted(scores, key=lambda x: -x[0])
        if s > 0 and s * 2 >= meilleur
    ]
    if not retenues and etablissements_cites:
        # « chnowa fama fil ISB ? » : aucun sujet précis, on présente l'établissement cité
        retenues = candidates
    retenues = retenues[:MAX_FORMATIONS_DETAILLEES]

    if retenues:
        parties.append("\n## Détails des formations liées à la demande")
        for formation, etab in retenues:
            parties.append(_details(db, formation, etab, aujourd_hui))

    return "\n".join(parties)


MAX_CARACTERES_RAG = 2200   # valeur par défaut ; réglable avec RAG_MAX_CARACTERES (SA-58)

def formater_passages_officiels(
    passages: list[PassageTrouve], max_chars: int | None = None
) -> str:
    """Formate les passages retrouvés par la recherche vectorielle pour le prompt système."""
    if not passages:
        return ""
    max_chars = max_chars or settings.rag_max_caracteres

    lignes = [
        "## Extraits des documents officiels publiés (sources vérifiées)",
        "Utilise uniquement les faits présents dans ces extraits ou dans le catalogue ci-dessus. "
        "Cite le document source lorsque tu t'appuies sur un extrait.",
    ]
    total = sum(len(l) for l in lignes)

    for idx, passage in enumerate(passages, start=1):
        citation = passage.source.get("citation") or passage.source.get(
            "titre_document", "Document officiel"
        )
        extrait = " ".join((passage.texte or "").split())
        bloc = f"[Source {idx} : {citation} | pertinence : {passage.score:.2f}]\n{extrait}"

        if idx > 1 and total + len(bloc) > max_chars:
            break
        lignes.append(bloc)
        total += len(bloc)

    return "\n\n".join(lignes)