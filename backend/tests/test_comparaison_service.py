"""Tests unitaires et d'intégration du service de comparaison (SA-71)."""

from decimal import Decimal
from unittest.mock import MagicMock

from app.services.comparaison_service import (
    MatiereCandidatInput,
    MatiereOfficielle,
    analyser,
    charger_matieres_candidat,
    charger_matieres_officielles,
    comparer,
)


def _faux_embedder(textes: list[str]) -> list[list[float]]:
    vecteurs: list[list[float]] = []
    for t in textes:
        tl = t.lower()
        if "java" in tl or "objet" in tl or "poo" in tl:
            vecteurs.append([1.0, 0.0, 0.0])
        elif "reseau" in tl or "réseau" in tl:
            vecteurs.append([0.0, 1.0, 0.0])
        elif "base" in tl or "sql" in tl:
            vecteurs.append([0.0, 0.0, 1.0])
        else:
            vecteurs.append([0.1, 0.1, 0.1])
    return vecteurs


def test_correspondance_complete_et_taux():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6, volume_horaire=48)]
    off = [
        MatiereOfficielle(
            id=101,
            code="GL-101",
            nom="Programmation Orientée Objet Java",
            credits=6,
            volume_horaire=48,
            annee_niveau=1,
        )
    ]
    res = comparer(cand, off, embedder=_faux_embedder)
    assert res.nb_officielles == 1
    assert res.nb_couvertes == 1
    assert res.nb_partielles == 0
    assert res.nb_manquantes == 0
    assert res.taux_indicatif == 100.0


def test_correspondance_partielle():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=2, volume_horaire=15)]
    off = [
        MatiereOfficielle(
            id=101,
            code="GL-101",
            nom="Programmation Orientée Objet Java",
            credits=8,
            volume_horaire=60,
            annee_niveau=1,
        )
    ]
    res = comparer(cand, off, embedder=_faux_embedder)
    assert res.nb_partielles == 1
    assert res.taux_indicatif == 50.0
    assert len(res.matieres_partielles) == 1


def test_matiere_manquante():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6)]
    off = [
        MatiereOfficielle(id=101, code="GL-101", nom="POO Java", credits=6, annee_niveau=1),
        MatiereOfficielle(
            id=102, code="RS-201", nom="Réseaux Informatiques", credits=5, annee_niveau=1
        ),
    ]
    res = comparer(cand, off, embedder=_faux_embedder)
    assert res.nb_couvertes == 1
    assert res.nb_manquantes == 1
    assert len(res.matieres_manquantes) == 1
    assert res.matieres_manquantes[0].nom_officiel == "Réseaux Informatiques"
    assert res.taux_indicatif == 50.0


def test_matiere_candidat_ne_couvre_qu_une_seule_officielle():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6)]
    off = [
        MatiereOfficielle(id=101, code="M1", nom="POO Java", credits=6, annee_niveau=1),
        MatiereOfficielle(id=102, code="M2", nom="POO Java Avancée", credits=6, annee_niveau=1),
    ]
    res = comparer(cand, off, embedder=_faux_embedder)
    assert res.nb_couvertes == 1
    assert res.nb_manquantes == 1


def test_prise_en_compte_credits_et_volume_horaire():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6, volume_horaire=48)]
    off = [
        MatiereOfficielle(
            id=101, code="M1", nom="POO Java", credits=6, volume_horaire=48, annee_niveau=1
        )
    ]
    res = comparer(cand, off, embedder=_faux_embedder)
    corr = res.correspondances[0]
    assert corr.score_credits == 1.0
    assert corr.score_volume == 1.0
    assert corr.score_global >= 0.70


def test_repli_lexical_si_embedding_en_panne():
    def _embedder_ko(textes: list[str]) -> list[list[float]]:
        raise RuntimeError("Service embedding indisponible")

    cand = [
        MatiereCandidatInput(
            id=1, intitule="Algorithmique et Structures de Données", credits=6
        )
    ]
    off = [
        MatiereOfficielle(
            id=101,
            code="ALGO-1",
            nom="Algorithmique et Structures de Données",
            credits=6,
            annee_niveau=1,
        )
    ]
    res = comparer(cand, off, embedder=_embedder_ko)
    assert any("embedding" in a.lower() for a in res.avertissements)
    assert res.nb_couvertes == 1
    assert res.taux_indicatif == 100.0


def test_liste_officielles_vide():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6)]
    res = comparer(cand, [], embedder=_faux_embedder)
    assert res.nb_officielles == 0
    assert res.taux_indicatif == 0.0


def test_taux_par_annee():
    cand = [MatiereCandidatInput(id=1, intitule="POO Java", credits=6, volume_horaire=48)]
    off = [
        MatiereOfficielle(
            id=101, code="A1-1", nom="POO Java", credits=6, volume_horaire=48, annee_niveau=1
        ),
        MatiereOfficielle(
            id=102,
            code="A2-1",
            nom="Réseaux Informatiques",
            credits=6,
            volume_horaire=48,
            annee_niveau=2,
        ),
    ]
    res_a1 = comparer(cand, [off[0]], embedder=_faux_embedder)
    res_a2 = comparer(cand, [off[1]], embedder=_faux_embedder)
    assert res_a1.taux_indicatif == 100.0
    assert res_a2.taux_indicatif == 0.0


def test_integration_adaptateur_db_et_analyser_avec_faux_embedder(monkeypatch):
    """Vérifie le chargement via DB et l'analyse globale + par année sans vrai embedder."""
    pm1 = MagicMock(programme_id=10, matiere_id=1, credits=Decimal("6.0"), volume_horaire=Decimal("48.0"))
    mat1 = MagicMock(id=1, code="GL-1", nom="POO Java", description="Programmation objet")
    prog1 = MagicMock(id=10, annee_niveau=1)

    pm2 = MagicMock(programme_id=20, matiere_id=2, credits=Decimal("5.0"), volume_horaire=Decimal("40.0"))
    mat2 = MagicMock(id=2, code="BD-2", nom="Bases de Données SQL", description="Modélisation")
    prog2 = MagicMock(id=20, annee_niveau=2)

    mat_cand = MagicMock(
        id=50,
        intitule="POO Java",
        description="Programmation orientée objet",
        credits=Decimal("6.0"),
        volume_horaire=Decimal("48.0"),
        note=Decimal("16.0"),
        origine="extraite",
        confiance="haute",
    )

    db = MagicMock()
    db.execute.return_value.all.return_value = [(pm1, mat1, prog1), (pm2, mat2, prog2)]
    db.scalars.return_value.all.return_value = [mat_cand]

    officielles = charger_matieres_officielles(db, formation_id=3)
    candidat = charger_matieres_candidat(db, demande_id=99)
    assert len(officielles) == 2
    assert len(candidat) == 1

    resultat = analyser(db, demande_id=99, formation_id=3, embedder=_faux_embedder)
    assert resultat.nb_officielles == 2
    assert resultat.nb_couvertes == 1
    assert resultat.nb_manquantes == 1
    assert resultat.taux_indicatif == 50.0
    assert resultat.taux_par_annee == {"1": 100.0, "2": 0.0}
