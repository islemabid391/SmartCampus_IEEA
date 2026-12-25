"""SA-102 : le script de préparation du pilote (créneaux de démo, idempotence)."""
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.roles import Role
from app.models.catalogue import Etablissement
from app.models.utilisateur import CreneauRendezVous, Utilisateur
from scripts import preparer_pilote
from uuid import uuid4


def test_jours_ouvres_ignorent_le_week_end():
    # vendredi 25 décembre 2026 : les 3 prochains jours ouvrés sont lundi, mardi, mercredi
    depart = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    jours = preparer_pilote.jours_ouvres(3, depart)
    assert [j.strftime("%Y-%m-%d") for j in jours] == ["2026-12-28", "2026-12-29", "2026-12-30"]
    assert all(j.weekday() < 5 and j.hour == 0 for j in jours)


def test_creer_creneaux_est_idempotent(db_session):
    db = db_session
    etab = db.scalars(select(Etablissement)).first() or Etablissement(code=uuid4().hex[:5].upper(), nom="Ecole demo")
    db.add(etab)
    db.flush()
    email = f"responsable.{uuid4().hex[:6]}@smartcampus.local"
    db.add(Utilisateur(email=email, mot_de_passe_hash="x", role=Role.RESPONSABLE,
                       nom="Demo", prenom="Resp", consentement_rgpd=True, etablissement_id=etab.id))
    db.commit()

    def nb():
        return db.scalar(select(func.count()).select_from(CreneauRendezVous).join(
            Utilisateur, Utilisateur.id == CreneauRendezVous.responsable_id).where(Utilisateur.email == email))

    premier = preparer_pilote.creer_creneaux(db, 2)
    assert premier["crees"] >= 2 * len(preparer_pilote.HORAIRES)
    n = nb()
    assert n == 2 * len(preparer_pilote.HORAIRES)
    second = preparer_pilote.creer_creneaux(db, 2)
    assert second["crees"] == 0 and nb() == n
