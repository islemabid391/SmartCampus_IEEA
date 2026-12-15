"""Tests SA-62 étape 2 : outils de lecture sur les vrais modèles du catalogue.

Base SQLite en mémoire : aucune dépendance à PostgreSQL ni au LLM. Seules les tables du
catalogue sont créées (les modèles utilisateur utilisent JSONB, propre à PostgreSQL).
"""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.tools import builtin
from app.agents.tools.base import StatutOutil, ToolContext
from app.agents.tools.registry import MAX_OUTILS_VISIBLES
from app.db.session import Base
from app.models.catalogue import (
    ConditionAdmission,
    Etablissement,
    Formation,
    Passerelle,
    Specialite,
    Tarif,
)

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite")

HIER = date.today() - timedelta(days=1)
LONG_TEXTE = "x" * 1200


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    modeles = (Etablissement, Formation, Specialite, Passerelle, ConditionAdmission, Tarif)
    Base.metadata.create_all(engine, tables=[m.__table__ for m in modeles])
    with Session(engine) as session:
        session.add_all(
            [
                Etablissement(id=1, code="IIT", nom="Institut International de Technologie"),
                Etablissement(id=2, code="ISB", nom="Institut Supérieur de Business"),
                Etablissement(id=3, code="ISA", nom="Institut Supérieur d'Architecture"),
                _formation(1, 1, "LIC-INFO", "Licence Informatique", "licence", 3, debouches=LONG_TEXTE),
                _formation(2, 1, "ING-INFO", "Cycle Ingénieur Informatique", "ingenieur", 3),
                _formation(3, 1, "PREPA-INT", "Cycle Préparatoire Intégré", "prepa", 2),
                _formation(4, 2, "LIC-GES", "Licence Gestion", "licence", 3),
                _formation(5, 1, "LIC-BROUILLON", "Licence Brouillon", "licence", 3, statut="brouillon"),
                Specialite(id=1, formation_id=2, nom="Génie logiciel"),
                # conditions de la formation 1 : valide, expirée, brouillon
                _condition(1, 1, "moyenne", Decimal("12.50"), "publie", None, None),
                _condition(2, 1, "dossier", None, "publie", None, HIER),
                _condition(3, 1, "diplome", None, "brouillon", None, None),
                # tarifs de la formation 1 : valide, brouillon, expiré
                _tarif(1, 1, Decimal("5200.00"), "publie", None),
                _tarif(2, 1, Decimal("9999.00"), "brouillon", None),
                _tarif(3, 1, Decimal("4000.00"), "publie", HIER),
                Passerelle(id=1, formation_id=1, formation_cible="Cycle Ingénieur Informatique",
                           conditions="Dossier + entretien", statut_publication="publie"),
                Passerelle(id=2, formation_id=1, formation_cible="Secret", statut_publication="brouillon"),
            ]
        )
        session.commit()
        yield session


def _formation(id_, etab, code, nom, cycle, duree, statut="publie", debouches=None):
    return Formation(id=id_, etablissement_id=etab, code=code, nom=nom, cycle=cycle,
                     duree_annees=duree, statut_publication=statut, debouches=debouches)


def _condition(id_, formation_id, type_, valeur_min, statut, valide_du, valide_au):
    return ConditionAdmission(id=id_, formation_id=formation_id, type=type_, valeur_min=valeur_min,
                              statut_publication=statut, valide_du=valide_du, valide_au=valide_au)


def _tarif(id_, formation_id, frais, statut, valide_au):
    return Tarif(id=id_, formation_id=formation_id, frais_scolarite=frais, devise="TND",
                 statut_publication=statut, valide_au=valide_au)


def _ctx(db, **kw):
    base = dict(db=db, role="visiteur", utilisateur_id=None, candidat_id=None, session_id=10,
                conversation_id=None, workflow="rag", trace_id="t-1")
    return ToolContext(**{**base, **kw})


def _appeler(nom, db, args=None, **ctx_kw):
    spec = builtin.construire_registre().get(nom)
    return spec.handler(_ctx(db, **ctx_kw), spec.schema_entree(**(args or {})))


# --- lister_formations -----------------------------------------------------------------

def test_lister_ne_renvoie_que_le_publie(db):
    res = _appeler("lister_formations", db)
    assert res.statut is StatutOutil.OK
    codes = {f["code"] for f in res.donnees["formations"]}
    assert codes == {"LIC-INFO", "ING-INFO", "PREPA-INT", "LIC-GES"}
    assert res.donnees["nombre"] == 4 and len(res.sources) == 4


def test_lister_filtre_cycle_et_etablissement(db):
    res = _appeler("lister_formations", db, {"cycle": "licence", "etablissement": "isb"})
    assert [f["code"] for f in res.donnees["formations"]] == ["LIC-GES"]


def test_lister_vide(db):
    res = _appeler("lister_formations", db, {"etablissement": "ISA"})
    assert res.statut is StatutOutil.VIDE


def test_lister_refuse_cycle_inconnu(db):
    with pytest.raises(ValidationError):
        builtin.ArgsListeFormations(cycle="doctorat")



# --- SA-65 : recherche par domaine -------------------------------------------------------

def test_lister_par_domaine_avec_synonyme(db):
    res = _appeler("lister_formations", db, {"recherche": "info"})          # « info » = informatique
    assert res.statut is StatutOutil.OK
    assert {f["code"] for f in res.donnees["formations"]} == {"LIC-INFO", "ING-INFO"}
    res = _appeler("lister_formations", db, {"recherche": "gestion"})
    assert [f["code"] for f in res.donnees["formations"]] == ["LIC-GES"]


def test_lister_domaine_combine_aux_autres_filtres(db):
    res = _appeler("lister_formations", db, {"recherche": "informatique", "cycle": "licence"})
    assert [f["code"] for f in res.donnees["formations"]] == ["LIC-INFO"]
    res = _appeler("lister_formations", db, {"recherche": "informatique", "etablissement": "ISB"})
    assert res.statut is StatutOutil.VIDE

def test_lister_avec_specialites_sans_tarif_ni_condition(db):
    res = _appeler("lister_formations", db, {"recherche": "informatique"})
    fiches = {f["code"]: f for f in res.donnees["formations"]}
    assert fiches["ING-INFO"]["specialites"] == ["Génie logiciel"]
    assert "specialites" not in fiches["LIC-INFO"]                       # aucune : champ absent
    texte = str(res.donnees)
    assert "5200" not in texte and "tarif" not in texte and "condition" not in texte


def test_lister_domaine_formations_liees(db):
    # la prépa ne cite pas l'informatique dans son nom, seulement dans sa description
    db.get(builtin.Formation, 3).description = "Mathématiques, physique et informatique."
    db.flush()
    res = _appeler("lister_formations", db, {"recherche": "informatique"})
    liens = {f["code"]: f["lien_avec_le_domaine"] for f in res.donnees["formations"]}
    assert set(liens) == {"LIC-INFO", "ING-INFO", "PREPA-INT"}                 # une seule liste
    assert [f["code"] for f in res.donnees["formations"]][-1] == "PREPA-INT"   # liée : en dernier
    assert liens["PREPA-INT"].startswith("formation liée") and liens["LIC-INFO"] == "dans le nom de la formation"
    assert res.donnees["nombre"] == 3 and "TOUTES" in res.donnees["note"] and len(res.sources) == 3
    res = _appeler("lister_formations", db, {"etablissement": "IIT"})          # sans domaine : pas d'étiquette
    assert "note" not in res.donnees
    assert all("lien_avec_le_domaine" not in f for f in res.donnees["formations"])
    
    
def test_lister_domaine_absent_ne_renvoie_rien(db):
    res = _appeler("lister_formations", db, {"recherche": "médecine"})
    assert res.statut is StatutOutil.VIDE and "médecine" in res.message
    res = _appeler("lister_formations", db, {"recherche": "brouillon"})     # formation non publiée
    assert res.statut is StatutOutil.VIDE

# --- consulter_formation ---------------------------------------------------------------

def test_formation_par_id_avec_specialites(db):
    res = _appeler("consulter_formation", db, {"formation_id": 2})
    fiche = res.donnees["formation"]
    assert fiche["nom"] == "Cycle Ingénieur Informatique" and fiche["specialites"] == ["Génie logiciel"]
    assert res.sources[0].type == "formation"


def test_formation_par_nom_sans_accent_ni_casse(db):
    res = _appeler("consulter_formation", db, {"formation": "INGENIEUR informatique"})
    assert res.statut is StatutOutil.OK and res.donnees["formation"]["id"] == 2


def test_formation_par_code(db):
    res = _appeler("consulter_formation", db, {"formation": "PREPA-INT"})
    assert res.donnees["formation"]["id"] == 3


def test_formation_ambigue_demande_une_clarification(db):
    res = _appeler("consulter_formation", db, {"formation": "licence"})
    assert res.statut is StatutOutil.CLARIFICATION_REQUISE
    assert {c["code"] for c in res.donnees["candidats"]} == {"LIC-INFO", "LIC-GES"}
    assert not res.utilisable


def test_formation_nom_exact_prime_sur_les_resultats_partiels(db):
    res = _appeler("consulter_formation", db, {"formation": "Licence Informatique"})
    assert res.statut is StatutOutil.OK and res.donnees["formation"]["id"] == 1


def test_formation_inconnue_ou_brouillon_est_introuvable(db):
    assert _appeler("consulter_formation", db, {"formation_id": 5}).statut is StatutOutil.VIDE
    assert _appeler("consulter_formation", db, {"formation": "Brouillon"}).statut is StatutOutil.VIDE
    assert _appeler("consulter_formation", db, {"formation": "100%"}).statut is StatutOutil.VIDE


def test_texte_long_est_tronque(db):
    res = _appeler("consulter_formation", db, {"formation_id": 1})
    debouches = res.donnees["formation"]["debouches"]
    assert len(debouches) == builtin.LONGUEUR_TEXTE_MAX and debouches.endswith("…")


def test_arguments_formation_vides_refuses():
    with pytest.raises(ValidationError):
        builtin.ArgsFormation()
    with pytest.raises(ValidationError):
        builtin.ArgsFormation(formation="   ")
    with pytest.raises(ValidationError):
        builtin.ArgsFormation(formation_id=1, candidat_id=3)


# --- conditions, tarifs, passerelles ---------------------------------------------------

def test_conditions_seulement_publiees_et_valides(db):
    res = _appeler("consulter_conditions_admission", db, {"formation_id": 1})
    assert res.statut is StatutOutil.OK
    (condition,) = res.donnees["conditions"]
    assert condition["type"] == "moyenne" and condition["valeur_min"] == 12.5
    assert [s.id for s in res.sources] == [1]


def test_conditions_vides(db):
    res = _appeler("consulter_conditions_admission", db, {"formation_id": 3})
    assert res.statut is StatutOutil.VIDE and "Préparatoire" in res.message


def test_tarifs_nombre_entier_et_devise(db):
    res = _appeler("consulter_tarifs", db, {"formation": "Licence Informatique"})
    (tarif,) = res.donnees["tarifs"]
    assert tarif["frais_scolarite"] == 5200 and isinstance(tarif["frais_scolarite"], int)
    assert tarif["devise"] == "TND" and res.sources[0].type == "tarif"


def test_tarifs_vides_et_ambigus(db):
    assert _appeler("consulter_tarifs", db, {"formation_id": 2}).statut is StatutOutil.VIDE
    assert _appeler("consulter_tarifs", db, {"formation": "licence"}).statut is StatutOutil.CLARIFICATION_REQUISE


def test_passerelles_publiees_seulement(db):
    res = _appeler("consulter_passerelles", db, {"formation_id": 1})
    assert [p["formation_cible"] for p in res.donnees["passerelles"]] == ["Cycle Ingénieur Informatique"]
    assert _appeler("consulter_passerelles", db, {"formation_id": 2}).statut is StatutOutil.VIDE


# --- lire_etat_dossier -----------------------------------------------------------------

class _FausseSession:
    """Remplace la session : le modèle Conversation (JSONB) n'existe pas en SQLite."""

    def __init__(self, conversation):
        self._conversation = conversation

    def get(self, modele, identifiant):
        return self._conversation


def _conversation(**kw):
    base = dict(id=7, session_id=10, utilisateur_id=None, memoire={"niveau_scolaire": "Bac", "moyenne": 14.5})
    return SimpleNamespace(**{**base, **kw})


def test_etat_dossier_proprietaire(db):
    session = _FausseSession(_conversation())
    res = _appeler("lire_etat_dossier", session, conversation_id=7, session_id=10)
    assert res.statut is StatutOutil.OK
    assert res.donnees["profil_connu"]["niveau_scolaire"] == "Bac"
    assert "objectif_professionnel" in res.donnees["informations_manquantes"]
    assert res.donnees["profil_complet"] is False


def test_etat_dossier_compte_connecte():
    session = _FausseSession(_conversation(session_id=None, utilisateur_id=5))
    res = _appeler("lire_etat_dossier", session, conversation_id=7, session_id=None, utilisateur_id=5)
    assert res.statut is StatutOutil.OK


@pytest.mark.parametrize("ctx_kw", [
    dict(session_id=99),                              # session d'un autre visiteur
    dict(session_id=None),                            # visiteur sans session
    dict(session_id=None, utilisateur_id=6),          # autre compte
    dict(conversation_id=None),                       # aucune conversation
])
def test_etat_dossier_refuse_les_autres(ctx_kw):
    session = _FausseSession(_conversation())
    ctx = dict(conversation_id=7, session_id=10) | ctx_kw
    res = _appeler("lire_etat_dossier", session, **ctx)
    assert res.statut is StatutOutil.REFUSE and res.donnees is None


# --- registre --------------------------------------------------------------------------

def test_registre_contient_les_outils_de_lecture_et_de_demarche():
    registre = builtin.construire_registre()
    assert registre.noms() == sorted([
        "consulter_conditions_admission", "consulter_formation", "consulter_passerelles",
        "consulter_tarifs", "lire_etat_dossier", "lister_formations",
        "recommander_formations",                                   # SA-66
        "preparer_preinscription", "preparer_rendez_vous",          # SA-76
    ])


@pytest.mark.parametrize("workflow", ["profil", "orientation", "rag", "admission", "suivi"])
@pytest.mark.parametrize("role", ["visiteur", "candidat"])
def test_catalogue_visible_reste_dans_la_limite(workflow, role):
    registre = builtin.construire_registre()
    catalogue = registre.catalogue_pour_llm(role=role, workflow=workflow)
    assert 1 <= len(catalogue) <= MAX_OUTILS_VISIBLES


def test_responsable_ne_voit_aucun_outil_du_chat():
    assert builtin.construire_registre().disponibles(role="responsable", workflow="rag") == []


def test_tous_les_outils_sont_en_lecture_seule():
    assert all(not spec.necessite_confirmation and spec.niveau == 0 for spec in builtin.OUTILS_LECTURE)
