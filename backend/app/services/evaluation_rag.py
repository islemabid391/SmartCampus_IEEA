"""Mesures de qualité du RAG (SA-58) : fonctions pures, sans base de données ni modèle.

Le jeu de questions (SA-57, `evaluation/rag/data/questions_rag.json`) décrit pour chaque question :
- `documents_attendus` : fichier(s) et page(s) qui doivent être retrouvés ;
- `preuves` : expressions régulières qui doivent apparaître dans le(s) passage(s) retrouvé(s) ;
- `mots_cles` / `mots_interdits` : expressions régulières pour juger la réponse rédigée ;
- `comportement_attendu` : repondre, repondre_partiellement, reconnaitre_limite, demander_precision.
"""
import re
from dataclasses import dataclass, field

REPONSES = {"repondre", "repondre_partiellement"}
KS = (1, 3, 5, 8, 10)
SEUILS = (0.0, 0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)


def a_une_source(question: dict) -> bool:
    return question["comportement_attendu"] in REPONSES and bool(question["documents_attendus"])


def _contient(texte: str, motif: str) -> bool:
    return re.search(motif, texte or "", re.IGNORECASE) is not None


def tous_presents(texte: str, motifs: list[str]) -> bool:
    return all(_contient(texte, m) for m in motifs)


def un_present(texte: str, motifs: list[str]) -> bool:
    return any(_contient(texte, m) for m in motifs)


def source_attendue(source: dict, question: dict) -> bool:
    """Le passage vient-il d'un fichier attendu, à une page attendue ?"""
    nom = source.get("nom_fichier") or ""
    debut = source.get("page_debut")
    fin = source.get("page_fin") or debut
    for doc in question["documents_attendus"]:
        if not nom.endswith(doc["fichier"]) and doc["fichier"] not in nom:
            continue
        if debut is None:                      # page inconnue : le fichier suffit
            return True
        if any(debut <= page <= fin for page in doc["pages"]):
            return True
    return False


@dataclass
class ResultatRecherche:
    question_id: str
    rang_source: int | None          # rang (1 = premier) du premier passage de la bonne source
    rang_contenu: int | None         # rang du premier passage où toutes les preuves sont présentes
    meilleur_score: float | None
    nb_passages: int


def evaluer_recherche(question: dict, passages: list) -> ResultatRecherche:
    """`passages` : liste triée de PassageTrouve (texte, score, source)."""
    rang_source = rang_contenu = None
    preuves = question.get("preuves") or question.get("mots_cles") or []
    for rang, p in enumerate(passages, start=1):
        if rang_source is None and a_une_source(question) and source_attendue(p.source, question):
            rang_source = rang
        if rang_contenu is None and a_une_source(question) and preuves and tous_presents(p.texte, preuves):
            rang_contenu = rang
    return ResultatRecherche(question["id"], rang_source, rang_contenu,
                             passages[0].score if passages else None, len(passages))


@dataclass
class MetriquesRecherche:
    nb_questions: int
    hit_source: dict[int, float] = field(default_factory=dict)     # k -> part de questions bien sourcées
    hit_contenu: dict[int, float] = field(default_factory=dict)    # k -> part de questions dont la preuve est dans le top k
    mrr: float = 0.0


def metriques_recherche(resultats: list[ResultatRecherche]) -> MetriquesRecherche:
    """Calculées sur les questions qui ont une réponse dans le corpus."""
    n = len(resultats)
    m = MetriquesRecherche(n)
    if n == 0:
        return m
    for k in KS:
        m.hit_source[k] = sum(r.rang_source is not None and r.rang_source <= k for r in resultats) / n
        m.hit_contenu[k] = sum(r.rang_contenu is not None and r.rang_contenu <= k for r in resultats) / n
    m.mrr = sum(1 / r.rang_source for r in resultats if r.rang_source) / n
    return m


def analyse_seuils(avec_reponse: list[ResultatRecherche], sans_reponse: list[ResultatRecherche],
                   seuils=SEUILS) -> list[dict]:
    """Pour chaque seuil de score minimal : combien de bonnes réponses sont conservées (rappel)
    et combien de questions sans réponse ne remontent plus aucun passage (abstention)."""
    lignes = []
    for s in seuils:
        garde = sum((r.meilleur_score or 0) >= s and r.rang_source is not None for r in avec_reponse)
        muet = sum((r.meilleur_score or 0) < s for r in sans_reponse)
        lignes.append({
            "seuil": s,
            "rappel": garde / len(avec_reponse) if avec_reponse else None,
            "abstention": muet / len(sans_reponse) if sans_reponse else None,
        })
    return lignes


def couverture_decoupage(question: dict, chunks: list[dict]) -> dict:
    """Mesure du découpage seul. `chunks` : [{fichier, page_debut, page_fin, texte}] (texte vectorisé).

    - `dans_le_corpus` : chaque preuve figure dans au moins un passage du fichier attendu
      (sinon l'extraction a perdu l'information) ;
    - `dans_un_passage` : toutes les preuves figurent ensemble dans un même passage.
    """
    preuves = question.get("preuves") or question.get("mots_cles") or []
    fichiers = {d["fichier"] for d in question["documents_attendus"]}
    candidats = [c for c in chunks if c["fichier"] in fichiers]
    return {
        "dans_le_corpus": all(any(_contient(c["texte"], p) for c in candidats) for p in preuves),
        "dans_un_passage": any(tous_presents(c["texte"], preuves) for c in candidats),
        "multi_passages": len({page for d in question["documents_attendus"] for page in d["pages"]}) > 1,
    }


def juger_reponse(question: dict, reponse: str) -> dict:
    """Jugement automatique d'une réponse rédigée (à compléter par une relecture humaine).

    - mots-clés : tous présents (pour `reconnaitre_limite`, au moins une formule d'aveu) ;
    - `sujet` (optionnel, `reconnaitre_limite`) : la réponse doit parler de ce qui a été demandé (frais, date…) ;
    - mots interdits : aucun présent ;
    - une réponse vide est un échec.
    """
    reponse = reponse or ""
    motifs = question["mots_cles"]
    if question["comportement_attendu"] in {"reconnaitre_limite", "demander_precision"}:
        cles_ok = un_present(reponse, motifs) if motifs else True
    else:
        cles_ok = tous_presents(reponse, motifs)
    sujet = question.get("sujet")
    sujet_ok = un_present(reponse, sujet) if sujet else True
    interdits = [m for m in question["mots_interdits"] if _contient(reponse, m)]
    reussi = cles_ok and sujet_ok and not interdits and bool(reponse.strip())
    return {"mots_cles_ok": cles_ok and bool(reponse.strip()), "sujet_ok": sujet_ok, "interdits": interdits,
            "reussi": reussi}
