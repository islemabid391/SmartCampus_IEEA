"""Lecture du catalogue publié : formations, spécialités et passerelles.

Ces fonctions ne renvoient que des données au statut « publie » : un brouillon ou une
donnée archivée ne doit jamais atteindre l'assistant. Les conditions d'admission et les
tarifs ont déjà leurs fonctions `get_*_officielles` (valides à la date du jour).
"""

import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalogue import Etablissement, Formation, Passerelle, Specialite
from app.services.contexte_service import MOTS_VIDES, SYNONYMES, _mots_du_texte

PUBLIE = "publie"
LIMITE_PAR_DEFAUT = 20
LIMITE_CATALOGUE_RECHERCHE = 500


def lister_formations_publiees(
    db: Session,
    *,
    cycle: str | None = None,
    etablissement_code: str | None = None,
    recherche: str | None = None,
    limite: int = LIMITE_PAR_DEFAUT,
) -> list[tuple[Formation, Etablissement]]:
    """Formations publiées, filtrables par cycle, code d'établissement (IIT, ISB, ISA...)
    et domaine (SA-65).

    `recherche` : mots du domaine en français, tunisien ou Arabizi (« informatique », « info »,
    « gestion »...). Les synonymes sont ceux du contexte officiel du chat ; les formations les
    plus proches viennent en tête et une formation sans aucun mot commun est écartée.
    """
    mots = _mots_domaine(recherche)
    requete = (
        select(Formation, Etablissement)
        .join(Etablissement, Etablissement.id == Formation.etablissement_id)
        .where(Formation.statut_publication == PUBLIE)
    )
    if cycle:
        requete = requete.where(Formation.cycle == cycle)
    if etablissement_code:
        requete = requete.where(func.lower(Etablissement.code) == etablissement_code.strip().lower())
    requete = requete.order_by(Etablissement.code, Formation.cycle, Formation.nom)
    if not mots:
        return [(f, e) for f, e in db.execute(requete.limit(limite)).all()]
    notes = [(_score_domaine(f, mots), f, e)
             for f, e in db.execute(requete.limit(LIMITE_CATALOGUE_RECHERCHE)).all()]
    retenues = sorted((n for n in notes if n[0] > 0), key=lambda n: -n[0])   # tri stable
    return [(f, e) for _, f, e in retenues[:limite]]



def lister_formations_par_domaine(
    db: Session,
    recherche: str,
    *,
    cycle: str | None = None,
    etablissement_code: str | None = None,
    limite: int = LIMITE_PAR_DEFAUT,
) -> tuple[list[tuple[Formation, Etablissement]], list[tuple[Formation, Etablissement]]]:
    """Formations d'un domaine, en deux groupes (SA-65) :
    - principales : le domaine est dans le NOM (« Licence en Informatique ») ;
    - liées : le domaine n'apparaît que dans la description ou les débouchés
      (ex. le cycle préparatoire, qui mène au cycle ingénieur en informatique).
    """
    mots = _mots_domaine(recherche)
    lignes = lister_formations_publiees(
        db, cycle=cycle, etablissement_code=etablissement_code, recherche=recherche, limite=limite
    )
    principales, liees = [], []
    for f, e in lignes:
        nom = _mots_du_texte(f"{f.nom} {f.cycle}")
        (principales if any(v & nom for v in mots) else liees).append((f, e))
    return principales, liees

def _mots_domaine(recherche: str | None) -> list[set[str]]:
    """Pour chaque mot utile : le mot et son synonyme du catalogue (« gestion » → {gestion, business})."""
    mots = []
    for mot in normaliser(recherche or "").split():
        if len(mot) < 3 or mot in MOTS_VIDES:
            continue
        variantes = {mot.rstrip("s") or mot}
        if mot in SYNONYMES:
            variantes.add(SYNONYMES[mot].rstrip("s"))
        mots.append(variantes)
    return mots


def _score_domaine(formation: Formation, mots: list[set[str]]) -> int:
    """Mots retrouvés entiers dans la formation : 2 dans le nom, 1 dans la description / débouchés."""
    nom = _mots_du_texte(f"{formation.nom} {formation.cycle}")
    reste = _mots_du_texte(f"{formation.description or ''} {formation.debouches or ''}")
    score = 0
    for variantes in mots:
        if variantes & nom:
            score += 2
        elif variantes & reste:
            score += 1
    return score


def get_formation_publiee(db: Session, formation_id: int) -> tuple[Formation, Etablissement] | None:
    ligne = db.execute(
        select(Formation, Etablissement)
        .join(Etablissement, Etablissement.id == Formation.etablissement_id)
        .where(Formation.id == formation_id, Formation.statut_publication == PUBLIE)
    ).first()
    return (ligne[0], ligne[1]) if ligne else None


def rechercher_formations_par_nom(
    db: Session, texte: str, limite: int = 5
) -> list[tuple[Formation, Etablissement]]:
    """Formations publiées dont le nom ou le code contient tous les mots du texte.

    La comparaison ignore la casse et les accents (« ingenieur » trouve « Ingénieur »), ce que
    ILIKE ne fait pas. Le catalogue publié est petit : le filtrage se fait en Python, sans
    extension PostgreSQL, et fonctionne de la même façon en test.
    """
    mots = [m for m in normaliser(texte).split() if len(m) >= 2][:5]
    if not mots:
        return []
    toutes = lister_formations_publiees(db, limite=LIMITE_CATALOGUE_RECHERCHE)
    trouvees = [
        (f, e)
        for f, e in toutes
        if all(mot in normaliser(f"{f.nom} {f.code}") for mot in mots)
    ]
    return sorted(trouvees, key=lambda ligne: ligne[0].nom)[:limite]


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, ponctuation remplacée par des espaces."""
    decompose = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", sans_accents.lower()))

def get_specialites_par_formation(db: Session, formation_ids: list[int]) -> dict[int, list[str]]:
    """Noms des spécialités de plusieurs formations, en une seule requête (SA-65)."""
    if not formation_ids:
        return {}
    resultat: dict[int, list[str]] = {}
    for spec in db.scalars(
        select(Specialite).where(Specialite.formation_id.in_(formation_ids)).order_by(Specialite.nom)
    ):
        resultat.setdefault(spec.formation_id, []).append(spec.nom)
    return resultat

def get_specialites(db: Session, formation_id: int) -> list[Specialite]:
    return list(
        db.scalars(
            select(Specialite).where(Specialite.formation_id == formation_id).order_by(Specialite.nom)
        ).all()
    )


def get_passerelles_publiees(db: Session, formation_id: int) -> list[Passerelle]:
    return list(
        db.scalars(
            select(Passerelle)
            .where(Passerelle.formation_id == formation_id, Passerelle.statut_publication == PUBLIE)
            .order_by(Passerelle.id)
        ).all()
    )
