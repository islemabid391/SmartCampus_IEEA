"""Conditions d'admission en cycle ingénieur et passerelles de l'IIT.

Source : document officiel IIT « Critères d'admission » (réf. DC-SC-17, 17/06/2025),
recopié dans seed/real/curation.yaml puis dans catalogue_reel.json par build_catalogue.
Avant, les 5 filières d'ingénieur n'avaient aucune condition et aucune passerelle n'existait :
l'agent répondait « pas d'information » à « bac math, je veux faire le cycle ingénieur ».
"""

import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.agents.tools.builtin import LONGUEUR_CONDITION_MAX
from app.db.session import SessionLocal, engine
from app.models.catalogue import ConditionAdmission, Formation, Passerelle


CATALOGUE = Path(__file__).resolve().parents[1] / "seed" / "real" / "catalogue_reel.json"
FILIERES = ["IIT-ING-INFO", "IIT-ING-CIVIL", "IIT-ING-PROCEDES", "IIT-ING-MECANIQUE", "IIT-ING-INDUSTRIEL"]
REFERENCE = "DC-SC-17"


@pytest.fixture(scope="module")
def formations():
    data = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    return {f["code"]: f for f in data["formations"]}


# ----------------------------------------------------------------------------- catalogue

@pytest.mark.parametrize("code", FILIERES)
def test_chaque_filiere_ingenieur_a_ses_conditions_officielles(formations, code):
    [condition] = formations[code]["conditions"]
    assert condition["type"] == "diplome"
    assert "cycle préparatoire" in condition["description"]
    assert "licence" in condition["description"]
    assert REFERENCE in condition["description"]               # la source est citée
    assert len(condition["description"]) <= LONGUEUR_CONDITION_MAX   # jamais tronquée par l'outil


def test_liste_des_licences_du_genie_informatique(formations):
    description = formations["IIT-ING-INFO"]["conditions"][0]["description"]
    for specialite in ("Mathématiques et informatique", "Informatique de gestion",
                       "Ingénierie logicielle et systèmes d'information", "Systèmes mobiles et Internet des objets"):
        assert specialite in description
    assert "(MP/PC/PT)" in description


def test_genie_civil_sans_restriction_de_filiere_preparatoire(formations):
    assert "(MP/PC/PT)" not in formations["IIT-ING-CIVIL"]["conditions"][0]["description"]


def test_passerelles_du_cycle_preparatoire_vers_les_5_filieres(formations):
    passerelles = formations["IIT-CYCLE-PREPA"]["passerelles"]
    cibles = {p["formation_cible"] for p in passerelles}

    assert len(passerelles) == 5
    assert all("Ingénieur" in c and "(IIT)" in c for c in cibles)
    assert all(REFERENCE in p["conditions"] for p in passerelles)


def test_passerelle_mecatronique_vers_genie_mecanique(formations):
    [passerelle] = formations["IIT-LIC-MECATRONIQUE"]["passerelles"]
    assert "Génie Mécanique" in passerelle["formation_cible"]
    assert "à confirmer" in passerelle["conditions"]          # intitulé proche, pas identique


# ----------------------------------------------------------------------------- build_catalogue

def _build_catalogue():
    """build_catalogue dépend des outils de collecte (bs4, yaml), absents du conteneur backend."""
    pytest.importorskip("bs4")
    pytest.importorskip("yaml")
    from scripts.scrape import build_catalogue
    return build_catalogue


def test_build_lit_les_passerelles_de_la_curation():
    make_formation = _build_catalogue().make_formation
    page = {"etablissement": "IIT", "code": "X", "cycle": "prepa", "url": "https://iit.tn/x",
            "passerelles": [{"formation_cible": "Cycle ingénieur", "conditions": "Avec le diplôme."}]}

    f = make_formation(page, {"titre": "X"}, "2026-12-18")

    assert f["passerelles"] == [{"formation_cible": "Cycle ingénieur", "conditions": "Avec le diplôme.",
                                 "statut_publication": "publie"}]


def test_validation_refuse_une_passerelle_sans_cible():
    build_catalogue = _build_catalogue()
    make_formation, validate = build_catalogue.make_formation, build_catalogue.validate
    page = {"etablissement": "IIT", "code": "X", "cycle": "prepa", "url": "https://iit.tn/x", "duree_annees": 2,
            "passerelles": [{"formation_cible": " ", "conditions": "?"}]}
    cat = {"etablissements": [{"code": "IIT"}], "matieres": [],
           "formations": [make_formation(page, {"titre": "X"}, "2026-12-18")]}

    assert "X : passerelle sans formation_cible" in validate(cat)


# ----------------------------------------------------------------------------- base et outils

@pytest.fixture(scope="module")
def base_reelle():
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Base PostgreSQL indisponible")
    from scripts.seed import main
    main(["--source", "real"])


def test_seed_charge_conditions_et_passerelles(base_reelle):
    with SessionLocal() as db:
        prepa = db.scalar(select(Formation).where(Formation.code == "IIT-CYCLE-PREPA"))
        info = db.scalar(select(Formation).where(Formation.code == "IIT-ING-INFO"))
        passerelles = db.scalars(select(Passerelle).where(Passerelle.formation_id == prepa.id)).all()
        conditions = db.scalars(select(ConditionAdmission).where(ConditionAdmission.formation_id == info.id)).all()

    assert len(passerelles) == 5
    assert any(REFERENCE in c.description for c in conditions)


def test_outils_renvoient_les_donnees_officielles(base_reelle):
    from app.agents.tools.base import StatutOutil, ToolContext
    from app.agents.tools.builtin import construire_registre
    from app.agents.tools.executor import ToolExecutor

    with SessionLocal() as db:
        contexte = ToolContext(db=db, role="visiteur", utilisateur_id=None, candidat_id=None, session_id=None,
                               conversation_id=None, workflow="rag", trace_id="test")
        executor = ToolExecutor(construire_registre())
        passerelles = executor.executer("consulter_passerelles", {"formation": "IIT-CYCLE-PREPA"}, contexte)
        conditions = executor.executer("consulter_conditions_admission", {"formation": "IIT-ING-INFO"}, contexte)
        db.rollback()

    assert passerelles.statut is StatutOutil.OK
    assert len(passerelles.donnees["passerelles"]) == 5
    assert conditions.statut is StatutOutil.OK
    [texte] = [c["description"] for c in conditions.donnees["conditions"] if REFERENCE in c["description"]]
    assert texte.endswith("17/06/2025).")                     # texte complet, source comprise
