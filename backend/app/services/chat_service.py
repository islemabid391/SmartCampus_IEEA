"""Construction de la conversation envoyée au LLM (dialogue multi-tours)."""

import logging
import re
from typing import Iterable, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.prompts import SYSTEM_PROMPT
from app.models.catalogue import (
    ConditionAdmission,
    Etablissement,
    Formation,
    Specialite,
    Tarif,
)
from app.models.utilisateur import Conversation, Message, SessionVisiteur
from app.services import llm_service
from app.services.contexte_service import (
    construire_contexte_officiel as _construire_contexte_officiel_service,  # noqa: F401
    formater_passages_officiels,
)
from app.services.embedding_service import EmbeddingError
from app.services.memoire_service import (
    ajouter_message,
    get_historique,
    get_memoire,
    mettre_a_jour_memoire,
)
from app.services.quota_service import verifier_quota_messages
from app.services.recherche_service import PassageTrouve, rechercher_passages

logger = logging.getLogger(__name__)

# champ de la mémoire -> libellé lisible par le modèle
LIBELLES_MEMOIRE = {
    "niveau_scolaire": "Niveau scolaire",
    "section_bac": "Section du bac",
    "moyenne": "Moyenne",
    "matieres_preferees": "Matières préférées",
    "centres_interet": "Centres d'intérêt",
    "objectif_professionnel": "Objectif professionnel",
    "contraintes": "Contraintes",
}


class MessageLike(Protocol):
    role: str
    contenu: str


def texte_memoire(memoire: dict) -> str:
    """Informations déjà connues sur le visiteur, en texte (vide s'il n'y en a pas)."""
    lignes = []
    for champ, libelle in LIBELLES_MEMOIRE.items():
        valeur = memoire.get(champ)
        if valeur in (None, "", []):
            continue
        if isinstance(valeur, list):
            valeur = ", ".join(str(v) for v in valeur)
        lignes.append(f"- {libelle} : {valeur}")
    return "\n".join(lignes)


def limiter_historique(
    historique: Iterable[MessageLike], budget_caracteres: int
) -> list[MessageLike]:
    """Garde les messages les plus récents dont le total tient dans le budget.

    Les plus anciens sont retirés en premier. Le message le plus récent est toujours
    conservé, même s'il dépasse seul le budget.
    """
    gardes: list[MessageLike] = []
    total = 0
    for message in reversed(list(historique)):
        taille = len(message.contenu)
        if gardes and total + taille > budget_caracteres:
            break
        gardes.append(message)
        total += taille
    gardes.reverse()
    return gardes


def extraire_infos_memoire(texte: str) -> dict:
    """Extrait des informations de profil explicites (FR / Darija / Arabizi)."""
    t = (texte or "").lower()
    infos: dict = {}

    if re.search(r"\bbac\s*(info|informatique|sc\s*info)\b", t):
        infos["section_bac"] = "Informatique"
    elif re.search(r"\bbac\s*(math|maths|mathématiques)\b", t):
        infos["section_bac"] = "Mathématiques"
    elif re.search(r"\bbac\s*(tech|technique|sciences techniques)\b", t):
        infos["section_bac"] = "Sciences techniques"
    elif re.search(r"\bbac\s*(sc|sciences|expérimentales)\b", t):
        infos["section_bac"] = "Sciences expérimentales"
    elif re.search(r"\bbac\s*(eco|éco|économie|gestion)\b", t):
        infos["section_bac"] = "Économie et gestion"

    if any(k in t for k in ("ingenieur", "ingénieur", "ingenierie", "ingénierie")):
        infos["objectif_professionnel"] = "Cycle ingénieur / Ingénierie"
    elif any(k in t for k in ("master", "mastère", "mastere")):
        infos["objectif_professionnel"] = "Mastère"
    elif "licence" in t:
        infos["objectif_professionnel"] = "Licence"

    interets: list[str] = []
    if any(
        k in t
        for k in (
            "info",
            "informatique",
            "ia",
            "intelligence artificielle",
            "logiciel",
            "développement",
        )
    ):
        interets.append("Informatique")
    if any(
        k in t
        for k in ("mecanic", "mécanique", "mécatronique", "mecatronique")
    ):
        interets.append("Mécanique / Mécatronique")
    if any(
        k in t
        for k in ("business", "marketing", "comptabilit", "finance", "gestion")
    ):
        interets.append("Business / Gestion")
    if any(k in t for k in ("archi", "architecture")):
        interets.append("Architecture")
    if interets:
        infos["centres_interet"] = interets

    match_moy = re.search(r"\bmoyenne\s*(?:de\s*)?([0-2]?\d(?:[.,]\d{1,2})?)\b", t)
    if match_moy:
        val = float(match_moy.group(1).replace(",", "."))
        if 0.0 <= val <= 20.0:
            infos["moyenne"] = val

    return infos


def _tronquer(texte: str | None, limite: int = 150) -> str:
    """Compacte les espaces et borne la longueur d'un champ texte."""
    propre = " ".join((texte or "").split())
    if len(propre) <= limite:
        return propre
    return propre[: limite - 1].rstrip() + "…"


def _score_pertinence(formation: Formation, question_lower: str) -> int:
    """Classe en tête les formations qui correspondent le mieux à la question."""
    texte_cible = f"{formation.code} {formation.nom} {formation.cycle}".lower()
    mots = [
        m
        for m in re.findall(r"[a-zàâéèêëîïôùûüç0-9]+", question_lower)
        if len(m) >= 3
    ]
    score = 0
    for mot in mots:
        if mot in texte_cible:
            score += 2
    if (
        any(k in question_lower for k in ("genie", "génie", "ingenieur", "ingénieur"))
        and formation.cycle == "ingenieur"
    ):
        score += 4
    if any(k in question_lower for k in ("info", "informatique")) and "info" in texte_cible:
        score += 5
    if any(k in question_lower for k in ("mecanic", "mécanique")) and "mecanic" in texte_cible:
        score += 4
    if any(k in question_lower for k in ("prepa", "prépa")) and formation.cycle == "prepa":
        score += 3
    return score


def construire_contexte_officiel(
    db: Session, question: str, max_chars: int = 2400
) -> str:
    """Construit un bloc CONTEXTE OFFICIEL concis et priorisé à partir des données publiées."""
    q = (question or "").lower()

    stmt = (
        select(Formation, Etablissement)
        .join(Etablissement, Etablissement.id == Formation.etablissement_id)
        .where(Formation.statut_publication == "publie")
    )

    if "isb" in q or "business" in q or "comptabilit" in q or "marketing" in q:
        stmt = stmt.where(Etablissement.code == "ISB")
    elif "isa" in q or "archi" in q:
        stmt = stmt.where(Etablissement.code == "ISA")
    elif any(
        mot in q
        for mot in (
            "iit",
            "ingenieur",
            "ingénieur",
            "genie",
            "génie",
            "info",
            "informatique",
            "mecanic",
            "mécanique",
            "prepa",
            "prépa",
        )
    ):
        stmt = stmt.where(Etablissement.code == "IIT")

    lignes_formations = list(
        db.execute(stmt.order_by(Etablissement.code, Formation.id)).all()
    )
    if not lignes_formations:
        return ""

    lignes_formations.sort(
        key=lambda pair: (-_score_pertinence(pair[0], q), pair[0].id)
    )

    formation_ids = [f.id for f, _ in lignes_formations]

    tarifs_rows = (
        db.execute(
            select(Tarif).where(
                Tarif.formation_id.in_(formation_ids),
                Tarif.statut_publication == "publie",
            )
        )
        .scalars()
        .all()
    )
    tarifs_par_formation: dict[int, list[Tarif]] = {}
    for tarif in tarifs_rows:
        tarifs_par_formation.setdefault(tarif.formation_id, []).append(tarif)

    conditions_rows = (
        db.execute(
            select(ConditionAdmission).where(
                ConditionAdmission.formation_id.in_(formation_ids),
                ConditionAdmission.statut_publication == "publie",
            )
        )
        .scalars()
        .all()
    )
    conditions_par_formation: dict[int, list[ConditionAdmission]] = {}
    for cond in conditions_rows:
        conditions_par_formation.setdefault(cond.formation_id, []).append(cond)

    specialites_rows = (
        db.execute(
            select(Specialite).where(Specialite.formation_id.in_(formation_ids))
        )
        .scalars()
        .all()
    )
    specialites_par_formation: dict[int, list[Specialite]] = {}
    for spec in specialites_rows:
        specialites_par_formation.setdefault(spec.formation_id, []).append(spec)

    en_tete = (
        "Établissements officiels : IIT = Institut International de Technologie, "
        "ISB = International School of Business, ISA = International School of Architecture. "
        "Seules les formations et tarifs listés ci-dessous avec leur code exact sont vérifiés."
    )
    if any(k in q for k in ("genie", "génie", "ingenieur", "ingénieur")) and any(
        k in q for k in ("info", "informatique")
    ):
        en_tete += (
            " Priorité : 'genie info' / 'génie informatique' désigne le cycle ingénieur "
            "(IIT-ING-INFO) et non la licence (IIT-LIC-INFO)."
        )

    blocs: list[str] = [en_tete]
    total_chars = len(en_tete)

    for formation, etab in lignes_formations:
        parties = [
            f"- [{etab.code}] {formation.nom} "
            f"(code: {formation.code}, cycle: {formation.cycle}, {formation.duree_annees} ans)"
        ]
        tarifs_form = tarifs_par_formation.get(formation.id, [])
        for tarif in tarifs_form:
            detail = (
                f" ({_tronquer(tarif.modalites_paiement, 55)})"
                if tarif.modalites_paiement
                else ""
            )
            parties.append(
                f"  Tarif : {tarif.frais_scolarite} {tarif.devise}{detail}"
            )

        if not tarifs_form and formation.description:
            parties.append(f"  Résumé : {_tronquer(formation.description, 120)}")

        specs = specialites_par_formation.get(formation.id, [])
        if specs:
            noms_specs = ", ".join(_tronquer(s.nom, 35) for s in specs[:4])
            parties.append(f"  Spécialités : {noms_specs}")

        for cond in conditions_par_formation.get(formation.id, []):
            seuil = (
                f" (min: {cond.valeur_min})" if cond.valeur_min is not None else ""
            )
            desc = f" — {_tronquer(cond.description, 95)}" if cond.description else ""
            parties.append(f"  Admission ({cond.type}){seuil}{desc}")

        bloc = "\n".join(parties)
        if len(blocs) > 1 and total_chars + len(bloc) > max_chars:
            break
        blocs.append(bloc)
        total_chars += len(bloc)

    return "\n".join(blocs)


def _requete_recherche_rag(question: str, precedents: list[str]) -> str:
    """Enrichit une question courte avec le dernier tour utilisateur pour la recherche."""
    q = (question or "").strip()
    if len(q.split()) <= 5 and precedents:
        return f"{precedents[-1].strip()} — {q}"
    return q


def rechercher_contexte_rag(
    db: Session,
    question: str,
    precedents: list[str] | None = None,
    max_chars_catalogue: int = 2400,
) -> tuple[str, list[PassageTrouve]]:
    """Combine le contexte officiel du catalogue et les passages vectoriels retrouvés (SA-54)."""
    contexte_catalogue = construire_contexte_officiel(
        db, question, max_chars=max_chars_catalogue
    )

    requete_rag = _requete_recherche_rag(question, precedents or [])
    try:
        passages = rechercher_passages(db, requete_rag)
    except EmbeddingError as exc:
        logger.warning(
            "Recherche RAG ignorée (service d'embedding indisponible) : %s", exc.message
        )
        passages = []

    bloc_passages = formater_passages_officiels(passages)
    parties = [p for p in (contexte_catalogue, bloc_passages) if p.strip()]
    return "\n\n".join(parties), passages


def construire_messages(
    question: str,
    historique: Iterable[MessageLike],
    memoire: dict | None = None,
    contexte_officiel: str | None = None,
    budget_caracteres: int | None = None,
) -> list[dict[str, str]]:
    """Liste de messages [{"role", "content"}] prête à être envoyée au LLM."""
    systeme = SYSTEM_PROMPT

    contexte = (contexte_officiel or "").strip()
    if contexte:
        systeme += (
            "\n\nCONTEXTE OFFICIEL (seule source des informations administratives — "
            "réponds uniquement à partir des informations vérifiées ci-dessous) :\n"
            + contexte
        )
    else:
        systeme += (
            "\n\nCONTEXTE OFFICIEL : Aucune source officielle trouvée pour cette demande. "
            "N'invente aucune information administrative et indique que les sources officielles "
            "ne contiennent pas cette information."
        )

    connu = texte_memoire(memoire or {})
    if connu:
        systeme += (
            "\n\nInformations déjà connues sur l'étudiant (ne les redemande pas) :\n"
            + connu
        )

    echanges = [m for m in historique if m.role in ("user", "assistant")]
    budget = (
        budget_caracteres
        if budget_caracteres is not None
        else min(settings.memoire_max_caracteres_contexte, 1800)
    )

    messages = [{"role": "system", "content": systeme}]
    for message in limiter_historique(echanges, budget):
        messages.append({"role": message.role, "content": message.contenu})
    messages.append({"role": "user", "content": question})
    return messages


def repondre_avec_rag(
    db: Session,
    conversation: Conversation,
    question: str,
    langue: str | None = None,
    session: SessionVisiteur | None = None,
) -> tuple[Message, llm_service.LLMReponse, list[PassageTrouve]]:
    """Pose la question au LLM avec les passages RAG retrouvés et renvoie aussi les sources."""
    if session is not None:
        verifier_quota_messages(db, session)

    historique = get_historique(db, conversation)
    precedents = [m.contenu for m in historique if m.role == "user"][-2:]
    contexte_officiel, passages = rechercher_contexte_rag(
        db, question, precedents, max_chars_catalogue=2400
    )
    messages = construire_messages(
        question,
        historique,
        get_memoire(conversation),
        contexte_officiel=contexte_officiel,
    )
    resultat = llm_service.appeler_llm(messages)

    ajouter_message(db, session, conversation, "user", question, langue=langue)
    reponse = ajouter_message(db, session, conversation, "assistant", resultat.texte)

    infos_extraites = extraire_infos_memoire(question)
    if infos_extraites:
        mettre_a_jour_memoire(db, conversation, infos_extraites)

    return reponse, resultat, passages


def repondre(
    db: Session,
    conversation: Conversation,
    question: str,
    langue: str | None = None,
    session: SessionVisiteur | None = None,
) -> tuple[Message, llm_service.LLMReponse]:
    """Pose la question au LLM dans le contexte de la conversation et enregistre l'échange."""
    reponse, resultat, _passages = repondre_avec_rag(
        db, conversation, question, langue=langue, session=session
    )
    return reponse, resultat