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

PUBLIE = "publie"
LIMITE_PAR_DEFAUT = 20
LIMITE_CATALOGUE_RECHERCHE = 500


def lister_formations_publiees(
    db: Session,
    *,
    cycle: str | None = None,
    etablissement_code: str | None = None,
    limite: int = LIMITE_PAR_DEFAUT,
) -> list[tuple[Formation, Etablissement]]:
    """Formations publiées, filtrables par cycle et par code d'établissement (IIT, ISB, ISA...)."""
    requete = (
        select(Formation, Etablissement)
        .join(Etablissement, Etablissement.id == Formation.etablissement_id)
        .where(Formation.statut_publication == PUBLIE)
    )
    if cycle:
        requete = requete.where(Formation.cycle == cycle)
    if etablissement_code:
        requete = requete.where(func.lower(Etablissement.code) == etablissement_code.strip().lower())
    requete = requete.order_by(Etablissement.code, Formation.cycle, Formation.nom).limit(limite)
    return [(f, e) for f, e in db.execute(requete).all()]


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
