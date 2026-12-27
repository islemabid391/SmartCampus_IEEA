"""Prépare la version pilote : données de démonstration prêtes à présenter (SA-102).

Depuis la racine du projet (services démarrés avec `docker compose up -d`) :
    docker compose exec backend python -m scripts.preparer_pilote

Étapes, toutes idempotentes (on peut relancer sans créer de doublons) :
    1. vérifie que la base est à jour (migrations Alembic) ;
    2. charge le catalogue de démonstration et les 3 comptes de démo (scripts.seed) ;
    3. charge la banque de questions de l'entretien (scripts.seed_entretien) ;
    4. propose des créneaux de rendez-vous à venir pour chaque responsable de démo ;
    5. affiche un bilan et les comptes à utiliser.

Options : --source real|demo (catalogue, « demo » par défaut), --jours N (créneaux sur N jours
ouvrés, 5 par défaut), --sans-creneaux.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, select

from app.db.session import SessionLocal, engine
from app.models.catalogue import Formation
from app.models.entretien import QuestionEntretien
from app.core.roles import Role
from app.models.utilisateur import CreneauRendezVous, Utilisateur
from app.schemas.rendez_vous import CreneauCreate
from app.services import rendez_vous_service
from scripts import seed, seed_entretien

RACINE = Path(__file__).resolve().parents[1]
HORAIRES = (time(9, 0), time(10, 0), time(11, 0), time(14, 0), time(15, 0))   # créneaux de 30 min
DUREE = timedelta(minutes=30)
LIEU = "Bureau d'admission (démo)"


def base_a_jour() -> tuple[bool, str, str]:
    """(à jour ?, révision en base, dernière révision du code)."""
    config = Config(str(RACINE / "alembic.ini"))
    config.set_main_option("script_location", str(RACINE / "alembic"))
    tete = ScriptDirectory.from_config(config).get_current_head()
    with engine.connect() as connexion:
        actuelle = MigrationContext.configure(connexion).get_current_revision()
    return actuelle == tete, str(actuelle), str(tete)


def jours_ouvres(nombre: int, depart: datetime | None = None) -> list[datetime]:
    """Les `nombre` prochains jours ouvrés (lundi à vendredi), à minuit UTC, à partir de demain."""
    jour = (depart or datetime.now(timezone.utc)).replace(hour=0, minute=0, second=0, microsecond=0)
    jours: list[datetime] = []
    while len(jours) < nombre:
        jour += timedelta(days=1)
        if jour.weekday() < 5:
            jours.append(jour)
    return jours


def creer_creneaux(db, nombre_jours: int) -> dict:
    """Ajoute des créneaux libres pour chaque responsable de démo ; ignore ceux qui existent déjà."""
    bilan = {"crees": 0, "existants": 0}
    responsables = db.scalars(select(Utilisateur).where(Utilisateur.role == Role.RESPONSABLE,
                                                        Utilisateur.email.like("%@smartcampus.local"))).all()
    for responsable in responsables:
        for jour in jours_ouvres(nombre_jours):
            for heure in HORAIRES:
                debut = jour.replace(hour=heure.hour, minute=heure.minute)
                existe = db.scalar(select(CreneauRendezVous.id).where(
                    CreneauRendezVous.responsable_id == responsable.id, CreneauRendezVous.debut == debut))
                if existe:
                    bilan["existants"] += 1
                    continue
                rendez_vous_service.creer_creneau(
                    db, responsable, CreneauCreate(debut=debut, fin=debut + DUREE, lieu_ou_lien=LIEU))
                bilan["crees"] += 1
    return bilan


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["real", "demo"], default="demo")
    ap.add_argument("--jours", type=int, default=5)
    ap.add_argument("--sans-creneaux", action="store_true")
    args = ap.parse_args(argv)

    print("1/4  Vérification de la base de données…")
    a_jour, actuelle, tete = base_a_jour()
    if not a_jour:
        print(f"     ERREUR : la base n'est pas à jour (base : {actuelle}, code : {tete}).")
        print("     Lance d'abord : docker compose exec backend alembic upgrade head")
        return 1
    print("     OK, migrations à jour.")

    print("2/4  Catalogue de démonstration et comptes de démo…")
    seed.main(["--source", args.source])

    print("3/4  Banque de questions de l'entretien…")
    seed_entretien.main()

    creneaux = None
    if args.sans_creneaux:
        print("4/4  Créneaux de rendez-vous : ignorés (--sans-creneaux).")
    else:
        print("4/4  Créneaux de rendez-vous des responsables de démo…")
        with SessionLocal() as db:
            creneaux = creer_creneaux(db, args.jours)
        print(f"     {creneaux['crees']} créé(s), {creneaux['existants']} déjà présent(s).")

    with SessionLocal() as db:
        publiees = db.scalar(select(func.count()).select_from(Formation).where(Formation.statut_publication == "publie"))
        questions = db.scalar(select(func.count()).select_from(QuestionEntretien))
    mot_de_passe = os.environ.get("SEED_DEMO_PASSWORD", seed.DEFAULT_DEMO_PASSWORD)
    print("\n=== Pilote prêt ===")
    print(f"Formations publiées : {publiees} | questions d'entretien : {questions}")
    print("Comptes de démo (mot de passe commun) :")
    for compte in ("candidat.demo", "responsable.iit", "responsable.isb"):
        print(f"  {compte}@smartcampus.local")
    print(f"Mot de passe : {mot_de_passe}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
