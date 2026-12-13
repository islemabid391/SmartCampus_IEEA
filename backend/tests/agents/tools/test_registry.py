"""Tests SA-62 étape 1 : contrat d'outil et registre (sans base de données ni LLM)."""

from typing import Literal

import pytest
from pydantic import Field, ValidationError

from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    SourceRef,
    StatutOutil,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.registry import (
    MAX_OUTILS_VISIBLES,
    OutilDejaEnregistre,
    ToolRegistry,
    schema_compact,
)


class ArgsTarifs(OutilEntree):
    formation_id: int | None = Field(default=None, description="Identifiant de la formation")
    cycle: Literal["licence", "prepa", "ingenieur"] | None = Field(
        default=None, description="Cycle d'études"
    )


class ArgsSansDescription(OutilEntree):
    formation_id: int


class ArgsAvecIdentite(OutilEntree):
    candidat_id: int = Field(description="Ne doit jamais venir du LLM")


def _handler(ctx, args):
    return ToolResult.ok("demo", {})


def _spec(nom="consulter_tarifs", schema=ArgsTarifs, niveau=NiveauAction.LECTURE,
          roles=("candidat",), workflows=("rag",), **kw):
    return ToolSpec(
        nom=nom,
        description="Donne les frais de scolarité officiels d'une formation.",
        exemples=("ch7al el frais ta3 el ingenieur ?",),
        schema_entree=schema,
        niveau=niveau,
        roles_autorises=frozenset(roles),
        workflows=frozenset(workflows),
        timeout_s=kw.get("timeout_s", 5.0),
        handler=_handler,
    )


# --- Validation d'une spécification -------------------------------------------------

def test_spec_valide():
    spec = _spec()
    assert spec.nom == "consulter_tarifs"
    assert not spec.necessite_confirmation


@pytest.mark.parametrize("nom", ["ConsulterTarifs", "x", "consulter-tarifs", "1outil"])
def test_nom_invalide_refuse(nom):
    with pytest.raises(ValueError, match="Nom d'outil invalide"):
        _spec(nom=nom)


def test_identite_interdite_dans_les_arguments():
    with pytest.raises(ValueError, match="identité interdits"):
        _spec(schema=ArgsAvecIdentite)


def test_parametre_sans_description_refuse():
    with pytest.raises(ValueError, match="description"):
        _spec(schema=ArgsSansDescription)


def test_schema_doit_heriter_de_outilentree():
    with pytest.raises(ValueError, match="OutilEntree"):
        _spec(schema=dict)


def test_timeout_et_roles_requis():
    with pytest.raises(ValueError, match="timeout"):
        _spec(timeout_s=0)
    with pytest.raises(ValueError, match="rôle"):
        _spec(roles=())
    with pytest.raises(ValueError, match="workflow"):
        _spec(workflows=())


def test_niveau_officiel_necessite_confirmation():
    assert _spec(niveau=NiveauAction.OFFICIELLE).necessite_confirmation


def test_arguments_inconnus_rejetes():
    with pytest.raises(ValidationError):
        ArgsTarifs(formation_id=1, candidat_id=99)


# --- Registre ----------------------------------------------------------------------

def test_enregistrement_et_doublon():
    registre = ToolRegistry()
    registre.enregistrer(_spec())
    assert "consulter_tarifs" in registre and len(registre) == 1
    assert registre.get("inconnu") is None
    with pytest.raises(OutilDejaEnregistre):
        registre.enregistrer(_spec())


def test_filtre_par_role_et_workflow():
    registre = ToolRegistry()
    registre.enregistrer(_spec("consulter_tarifs", roles=("candidat",), workflows=("rag",)))
    registre.enregistrer(_spec("stats_orientation", roles=("direction",), workflows=("rag",)))
    registre.enregistrer(_spec("calculer_score", roles=("candidat",), workflows=("orientation",)))

    noms = [s.nom for s in registre.disponibles(role="candidat", workflow="rag")]
    assert noms == ["consulter_tarifs"]
    assert registre.disponibles(role="visiteur", workflow="rag") == []


def test_filtre_par_niveau_maximum():
    registre = ToolRegistry()
    registre.enregistrer(_spec("lire_tarifs", niveau=NiveauAction.LECTURE))
    registre.enregistrer(_spec("preparer_inscription", niveau=NiveauAction.OFFICIELLE))
    lecture = registre.disponibles(role="candidat", workflow="rag", niveau_max=NiveauAction.LECTURE)
    assert [s.nom for s in lecture] == ["lire_tarifs"]


def test_catalogue_pour_llm_est_compact_et_sans_handler():
    registre = ToolRegistry()
    registre.enregistrer(_spec())
    (entree,) = registre.catalogue_pour_llm(role="candidat", workflow="rag")
    assert set(entree) == {"nom", "description", "exemples", "parametres"}
    assert entree["parametres"]["formation_id"] == {
        "type": "integer",
        "description": "Identifiant de la formation",
        "obligatoire": False,
    }
    assert entree["parametres"]["cycle"]["valeurs"] == ["licence", "prepa", "ingenieur"]


def test_catalogue_limite_le_nombre_d_outils_visibles():
    registre = ToolRegistry()
    for i in range(MAX_OUTILS_VISIBLES + 1):
        registre.enregistrer(_spec(f"outil_numero_{i}"))
    with pytest.raises(ValueError, match="Trop d'outils"):
        registre.catalogue_pour_llm(role="candidat", workflow="rag")


def test_schema_compact_champ_obligatoire():
    class Args(OutilEntree):
        nom_formation: str = Field(description="Nom de la formation")

    assert schema_compact(Args)["nom_formation"]["obligatoire"] is True


# --- Résultat ----------------------------------------------------------------------

def test_resultat_utilisable_seulement_si_ok():
    ok = ToolResult.ok("x", {"a": 1}, [SourceRef(type="tarif", id=3, libelle="Tarif 2026")])
    assert ok.utilisable and ok.sources[0].id == 3
    assert not ToolResult.vide("x", "aucune donnée").utilisable
    assert not ToolResult.echec("x", StatutOutil.TIMEOUT, "trop lent").utilisable
