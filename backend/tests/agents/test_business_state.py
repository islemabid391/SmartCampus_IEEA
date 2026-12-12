
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.agents.business_state import BusinessStateManager
from app.agents.router import EtapeDossier


def resultat_sql(valeur):
    """Simule le résultat d'une requête SQLAlchemy."""
    resultat = Mock()
    resultat.scalar_one_or_none.return_value = valeur
    return resultat


def profil_complet(**modifications):
    """Construit un profil académique de test complet."""
    donnees = {
        "niveau_scolaire": "Baccalauréat",
        "section_bac": "Sciences expérimentales",
        "moyenne": Decimal("15.50"),
        "matieres_preferees": ["Mathématiques"],
        "centres_interet": ["Informatique"],
        "objectif_professionnel": "Ingénieure en IA",
        "contraintes": "Aucune",
        "date_maj": datetime(2026, 12, 12, tzinfo=timezone.utc),
    }
    donnees.update(modifications)
    return SimpleNamespace(**donnees)


def preinscription_test(**modifications):
    donnees = {
        "id": 10,
        "utilisateur_id": 1,
        "formation_id": 5,
        "statut": "brouillon",
        "consentement": False,
        "date_creation": datetime(2026, 12, 11, tzinfo=timezone.utc),
    }
    donnees.update(modifications)
    return SimpleNamespace(**donnees)


def rendez_vous_test(**modifications):
    donnees = {
        "id": 20,
        "preinscription_id": 10,
        "statut": "propose",
        "date_heure": datetime(2026, 12, 20, tzinfo=timezone.utc),
    }
    donnees.update(modifications)
    return SimpleNamespace(**donnees)


class TestChampsManquants:

    def test_profil_absent(self):
        champs = BusinessStateManager._champs_manquants(None)

        assert champs == [
            "niveau_scolaire",
            "section_bac",
            "moyenne",
            "matieres_preferees",
            "centres_interet",
            "objectif_professionnel",
            "contraintes",
        ]

    def test_profil_complet(self):
        profil = profil_complet()

        assert BusinessStateManager._champs_manquants(profil) == []

    def test_moyenne_zero_est_valide(self):
        profil = profil_complet(moyenne=Decimal("0"))

        champs = BusinessStateManager._champs_manquants(profil)

        assert "moyenne" not in champs

    def test_champs_textuels_vides(self):
        profil = profil_complet(
            niveau_scolaire=" ",
            section_bac="",
            objectif_professionnel=" ",
            contraintes=None,
        )

        champs = BusinessStateManager._champs_manquants(profil)

        assert champs == [
            "niveau_scolaire",
            "section_bac",
            "contraintes",
            "objectif_professionnel",
        ] or set(champs) == {
            "niveau_scolaire",
            "section_bac",
            "objectif_professionnel",
            "contraintes",
        }

    def test_listes_vides_sont_manquantes(self):
        profil = profil_complet(
            matieres_preferees=[],
            centres_interet=[],
        )

        champs = BusinessStateManager._champs_manquants(profil)

        assert "matieres_preferees" in champs
        assert "centres_interet" in champs

    def test_matieres_et_interets_sont_independants(self):
        profil = profil_complet(
            matieres_preferees=["Mathématiques"],
            centres_interet=[],
        )

        champs = BusinessStateManager._champs_manquants(profil)

        assert "matieres_preferees" not in champs
        assert "centres_interet" in champs


class TestBusinessStateManager:

    def test_utilisateur_id_invalide(self):
        db = Mock()
        manager = BusinessStateManager(db)

        with pytest.raises(ValueError):
            manager.construire_snapshot(0)

        db.execute.assert_not_called()

    def test_candidat_sans_profil_ni_preinscription(self):
        db = Mock()
        db.execute.side_effect = [
            resultat_sql(None),
            resultat_sql(None),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == EtapeDossier.PROFIL_INCOMPLET
        assert snapshot.formation_choisie_id is None
        assert snapshot.preinscription_statut is None
        assert snapshot.qcm_statut is None
        assert snapshot.rdv_statut is None
        assert len(snapshot.champs_profil_manquants) == 7

    def test_profil_complet_sans_preinscription(self):
        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil_complet()),
            resultat_sql(None),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == EtapeDossier.PROFIL_OK
        assert snapshot.champs_profil_manquants == []
        assert snapshot.formation_choisie_id is None

    def test_preinscription_brouillon(self):
        preinscription = preinscription_test()

        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil_complet()),
            resultat_sql(preinscription),
            resultat_sql(None),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == EtapeDossier.PREINSCRIPTION_BROUILLON
        assert snapshot.formation_choisie_id == 5
        assert snapshot.preinscription_statut == "brouillon"
        assert snapshot.rdv_statut is None

    def test_preinscription_confirmee(self):
        preinscription = preinscription_test(
            statut="soumise",
            consentement=True,
        )

        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil_complet()),
            resultat_sql(preinscription),
            resultat_sql(None),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == EtapeDossier.PREINSCRIPTION_CONFIRMEE
        assert snapshot.formation_choisie_id == 5

    @pytest.mark.parametrize(
        ("statut_rdv", "etape_attendue"),
        [
            ("propose", EtapeDossier.RDV_PROPOSE),
            ("confirme", EtapeDossier.RDV_CONFIRME),
            ("realise", EtapeDossier.ENTRETIEN_REALISE),
        ],
    )
    def test_etapes_rendez_vous(self, statut_rdv, etape_attendue):
        preinscription = preinscription_test(
            statut="soumise",
            consentement=True,
        )
        rendez_vous = rendez_vous_test(statut=statut_rdv)

        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil_complet()),
            resultat_sql(preinscription),
            resultat_sql(rendez_vous),
            resultat_sql(None),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == etape_attendue
        assert snapshot.rdv_statut == statut_rdv

    def test_entretien_realise(self):
        preinscription = preinscription_test(
            statut="soumise",
            consentement=True,
        )
        rendez_vous = rendez_vous_test(statut="confirme")
        entretien = SimpleNamespace(
            rendez_vous_id=20,
            date_creation=datetime(2026, 12, 12, tzinfo=timezone.utc),
        )

        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil_complet()),
            resultat_sql(preinscription),
            resultat_sql(rendez_vous),
            resultat_sql(entretien),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.etape == EtapeDossier.ENTRETIEN_REALISE

    def test_derniere_activite(self):
        date_profil = datetime(2026, 12, 10, tzinfo=timezone.utc)
        date_preinscription = datetime(2026, 12, 11, tzinfo=timezone.utc)
        date_entretien = datetime(2026, 12, 12, tzinfo=timezone.utc)

        profil = profil_complet(date_maj=date_profil)
        preinscription = preinscription_test(
            date_creation=date_preinscription,
        )
        rendez_vous = rendez_vous_test(statut="confirme")
        entretien = SimpleNamespace(
            rendez_vous_id=20,
            date_creation=date_entretien,
        )

        db = Mock()
        db.execute.side_effect = [
            resultat_sql(profil),
            resultat_sql(preinscription),
            resultat_sql(rendez_vous),
            resultat_sql(entretien),
        ]

        snapshot = BusinessStateManager(db).construire_snapshot(1)

        assert snapshot.derniere_activite_utc == date_entretien
