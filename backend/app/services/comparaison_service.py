"""Service de comparaison des matières candidat aux programmes officiels (SA-71)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import math
import re
import unicodedata
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session


@dataclass
class MatiereOfficielle:
    id: int
    nom: str
    description: str | None = None
    credits: float | Decimal | None = None
    volume_horaire: float | Decimal | None = None
    code: str | None = None
    annee_niveau: int | str | None = None


@dataclass
class MatiereCandidatInput:
    id: int | None
    intitule: str
    description: str | None = None
    credits: float | Decimal | None = None
    volume_horaire: float | Decimal | None = None
    note: float | Decimal | None = None
    origine: str = "extraite"
    confiance: str = "haute"


@dataclass
class CorrespondanceMatiere:
    matiere_officielle_id: int
    code_officiel: str | None
    nom_officiel: str
    annee_niveau: int | str | None
    matiere_candidat_intitule: str | None
    statut: str  # "couverte" | "partielle" | "manquante"
    score_global: float
    score_contenu: float
    score_credits: float | None
    score_volume: float | None
    matiere_candidat_id: int | None = None   # permet au rapport de relier la ligne à la matière du dossier


@dataclass
class ResultatComparaison:
    taux_indicatif: float
    nb_officielles: int
    nb_couvertes: int
    nb_partielles: int
    nb_manquantes: int
    correspondances: list[CorrespondanceMatiere] = field(default_factory=list)
    matieres_manquantes: list[CorrespondanceMatiere] = field(default_factory=list)
    matieres_partielles: list[CorrespondanceMatiere] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)
    taux_par_annee: dict[str, float] = field(default_factory=dict)


def _normaliser(texte: str) -> str:
    norm = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


def _tokens(texte: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{2,}", _normaliser(texte))}


def _similarite_lexicale(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    union = ta | tb
    return len(ta & tb) / len(union) if union else 0.0


def _cosinus(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(float(x) * float(y) for x, y in zip(v1, v2))
    n1 = math.sqrt(sum(float(x) * float(x) for x in v1))
    n2 = math.sqrt(sum(float(y) * float(y) for y in v2))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (n1 * n2)))


def _to_float(val: float | Decimal | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) and f >= 0 else None


def _score_ratio(cand: float | None, off: float | None) -> float | None:
    if cand is None or off is None or off <= 0:
        return None
    ratio = min(cand, off) / max(cand, off)
    return max(0.0, min(1.0, ratio))


def comparer(
    candidat: list[MatiereCandidatInput],
    officielles: list[MatiereOfficielle],
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
) -> ResultatComparaison:
    avertissements: list[str] = []
    if not officielles:
        return ResultatComparaison(
            taux_indicatif=0.0,
            nb_officielles=0,
            nb_couvertes=0,
            nb_partielles=0,
            nb_manquantes=0,
            avertissements=["Aucune matière officielle trouvée pour la formation cible."],
        )

    textes_cand = [f"{m.intitule} {m.description or ''}".strip() for m in candidat]
    textes_off = [f"{m.code or ''} {m.nom} {m.description or ''}".strip() for m in officielles]

    vecteurs_cand: list[list[float]] | None = None
    vecteurs_off: list[list[float]] | None = None

    if embedder is not None and len(candidat) > 0:
        try:
            emb_c = embedder(textes_cand)
            emb_o = embedder(textes_off)
            vecteurs_cand = [[float(x) for x in v] for v in emb_c]
            vecteurs_off = [[float(x) for x in v] for v in emb_o]
            if len(vecteurs_cand) != len(candidat) or len(vecteurs_off) != len(officielles):
                raise ValueError("Dimensions d'embeddings incohérentes.")
        except Exception as exc:
            vecteurs_cand = None
            vecteurs_off = None
            avertissements.append(
                f"Embedding indisponible ({exc}) : bascule sur la similarité lexicale."
            )

    paires: list[tuple[float, int, int, CorrespondanceMatiere]] = []
    for i, mc in enumerate(candidat):
        c_cred = _to_float(mc.credits)
        c_vol = _to_float(mc.volume_horaire)
        for j, mo in enumerate(officielles):
            lex = _similarite_lexicale(textes_cand[i], textes_off[j])
            if vecteurs_cand is not None and vecteurs_off is not None:
                emb_sim = _cosinus(vecteurs_cand[i], vecteurs_off[j])
                contenu = 0.75 * emb_sim + 0.25 * lex
            else:
                contenu = lex

            s_cred = _score_ratio(c_cred, _to_float(mo.credits))
            s_vol = _score_ratio(c_vol, _to_float(mo.volume_horaire))

            composantes: list[tuple[float, float]] = [(contenu, 0.70)]
            if s_cred is not None:
                composantes.append((s_cred, 0.15))
            if s_vol is not None:
                composantes.append((s_vol, 0.15))

            poids_total = sum(p for _, p in composantes)
            score_global = sum(val * p for val, p in composantes) / poids_total

            corr = CorrespondanceMatiere(
                matiere_officielle_id=mo.id,
                code_officiel=mo.code,
                nom_officiel=mo.nom,
                annee_niveau=mo.annee_niveau,
                matiere_candidat_intitule=mc.intitule,
                matiere_candidat_id=mc.id,
                statut="manquante",
                score_global=round(score_global, 4),
                score_contenu=round(contenu, 4),
                score_credits=round(s_cred, 4) if s_cred is not None else None,
                score_volume=round(s_vol, 4) if s_vol is not None else None,
            )
            paires.append((score_global, i, j, corr))

    # Une matière du candidat ne peut couvrir qu'une seule matière officielle
    paires.sort(key=lambda item: item[0], reverse=True)
    cand_utilisees: set[int] = set()
    off_assignees: dict[int, CorrespondanceMatiere] = {}

    for score, i, j, corr in paires:
        if i in cand_utilisees or j in off_assignees:
            continue
        if score >= 0.70:
            corr.statut = "couverte"
            cand_utilisees.add(i)
            off_assignees[j] = corr
        elif score >= 0.40:
            corr.statut = "partielle"
            cand_utilisees.add(i)
            off_assignees[j] = corr

    correspondances: list[CorrespondanceMatiere] = []
    matieres_manquantes: list[CorrespondanceMatiere] = []
    matieres_partielles: list[CorrespondanceMatiere] = []

    nb_couvertes = 0
    nb_partielles = 0
    nb_manquantes = 0
    points = 0.0

    for j, mo in enumerate(officielles):
        if j in off_assignees:
            item = off_assignees[j]
            if item.statut == "couverte":
                nb_couvertes += 1
                points += 1.0
            else:
                nb_partielles += 1
                points += 0.5
                matieres_partielles.append(item)
            correspondances.append(item)
        else:
            nb_manquantes += 1
            manquante = CorrespondanceMatiere(
                matiere_officielle_id=mo.id,
                code_officiel=mo.code,
                nom_officiel=mo.nom,
                annee_niveau=mo.annee_niveau,
                matiere_candidat_intitule=None,
                statut="manquante",
                score_global=0.0,
                score_contenu=0.0,
                score_credits=None,
                score_volume=None,
            )
            correspondances.append(manquante)
            matieres_manquantes.append(manquante)

    taux_indicatif = round((points / len(officielles)) * 100.0, 2)

    return ResultatComparaison(
        taux_indicatif=taux_indicatif,
        nb_officielles=len(officielles),
        nb_couvertes=nb_couvertes,
        nb_partielles=nb_partielles,
        nb_manquantes=nb_manquantes,
        correspondances=correspondances,
        matieres_manquantes=matieres_manquantes,
        matieres_partielles=matieres_partielles,
        avertissements=avertissements,
    )


def charger_matieres_officielles(db: Session, formation_id: int) -> list[MatiereOfficielle]:
    """Charge les matières officielles d'une formation via ProgrammeMatiere, Matiere et Programme."""
    from app.models.catalogue import Matiere, Programme, ProgrammeMatiere

    stmt = (
        select(ProgrammeMatiere, Matiere, Programme)
        .join(Matiere, Matiere.id == ProgrammeMatiere.matiere_id)
        .join(Programme, Programme.id == ProgrammeMatiere.programme_id)
        .where(Programme.formation_id == formation_id)
        .order_by(Programme.annee_niveau.asc(), ProgrammeMatiere.matiere_id.asc())
    )
    rows = db.execute(stmt).all()
    resultat: list[MatiereOfficielle] = []
    for pm, mat, prog in rows:
        resultat.append(
            MatiereOfficielle(
                id=mat.id,
                nom=mat.nom,
                description=mat.description,
                credits=pm.credits,
                volume_horaire=getattr(pm, "volume_horaire", None),
                code=mat.code,
                annee_niveau=prog.annee_niveau,
            )
        )
    return resultat


def charger_matieres_candidat(db: Session, demande_id: int) -> list[MatiereCandidatInput]:
    """Charge les matières d'une demande d'équivalence."""
    from app.models.equivalence import MatiereCandidat

    stmt = (
        select(MatiereCandidat)
        .where(MatiereCandidat.demande_id == demande_id)
        .order_by(MatiereCandidat.id.asc())
    )
    rows = list(db.scalars(stmt).all())
    return [
        MatiereCandidatInput(
            id=m.id,
            intitule=m.intitule,
            description=m.description,
            credits=m.credits,
            volume_horaire=m.volume_horaire,
            note=m.note,
            origine=m.origine,
            confiance=m.confiance,
        )
        for m in rows
    ]


def _embedder_adapte(textes: list[str]) -> list[list[float]]:
    from app.services.embedding_service import generer_embeddings

    vecteurs = generer_embeddings(textes)
    return [[float(x) for x in v] for v in vecteurs]


def analyser(
    db: Session,
    demande_id: int,
    formation_id: int,
    embedder: Callable[[list[str]], list[list[float]]] | None = None,
) -> ResultatComparaison:
    """Compare les matières du candidat aux matières officielles et calcule aussi le taux par année."""
    candidat = charger_matieres_candidat(db, demande_id)
    officielles = charger_matieres_officielles(db, formation_id)
    emb_fn = embedder if embedder is not None else _embedder_adapte

    resultat = comparer(candidat, officielles, embedder=emb_fn)

    annees = sorted({str(m.annee_niveau) for m in officielles if m.annee_niveau is not None})
    for annee in annees:
        off_annee = [m for m in officielles if str(m.annee_niveau) == annee]
        res_annee = comparer(candidat, off_annee, embedder=emb_fn)
        resultat.taux_par_annee[annee] = res_annee.taux_indicatif

    return resultat
