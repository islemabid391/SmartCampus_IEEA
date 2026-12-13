
from typing import Literal

import pytest
from pydantic import Field

from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    StatutOutil,
    ToolContext,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.executor import ToolExecutor
from app.agents.tools.registry import ToolRegistry


class ArgsDemo(OutilEntree):
    formation_id: int = Field(description="Identifiant de la formation")


def handler_ok(ctx, args):
    return ToolResult.ok("outil_demo", {"formation_id": args.formation_id})


def creer_spec(
    handler=handler_ok,
    niveau=NiveauAction.LECTURE,
    roles=("candidat",),
    workflows=("rag",),
    timeout_s=5.0,
):
    return ToolSpec(
        nom="outil_demo",
        description="Outil de démonstration pour les tests.",
        exemples=("consulter la formation",),
        schema_entree=ArgsDemo,
        niveau=niveau,
        roles_autorises=frozenset(roles),
        workflows=frozenset(workflows),
        timeout_s=timeout_s,
        handler=handler,
    )


@pytest.fixture
def contexte():
    return ToolContext(
        db=None,
        role="candidat",
        utilisateur_id=1,
        candidat_id=1,
        session_id=None,
        conversation_id=10,
        workflow="rag",
        trace_id="test-trace",
    )


@pytest.fixture
def registre():
    registre = ToolRegistry()
    registre.enregistrer(creer_spec())
    return registre


def test_execution_reussie(registre, contexte):
    executor = ToolExecutor(registre)

    resultat = executor.executer(
        "outil_demo",
        {"formation_id": 12},
        contexte,
    )

    assert resultat.statut is StatutOutil.OK
    assert resultat.donnees == {"formation_id": 12}
    assert resultat.duree_ms >= 0


def test_outil_inconnu_refuse(registre, contexte):
    resultat = ToolExecutor(registre).executer(
        "outil_inconnu", {}, contexte
    )

    assert resultat.statut is StatutOutil.REFUSE


def test_role_non_autorise(registre, contexte):
    contexte_interdit = ToolContext(
        db=None,
        role="visiteur",
        utilisateur_id=None,
        candidat_id=None,
        session_id=5,
        conversation_id=10,
        workflow="rag",
        trace_id="test-trace",
    )

    resultat = ToolExecutor(registre).executer(
        "outil_demo", {"formation_id": 12}, contexte_interdit
    )

    assert resultat.statut is StatutOutil.REFUSE


def test_workflow_non_autorise(registre, contexte):
    contexte_interdit = ToolContext(
        db=None,
        role="candidat",
        utilisateur_id=1,
        candidat_id=1,
        session_id=None,
        conversation_id=10,
        workflow="suivi",
        trace_id="test-trace",
    )

    resultat = ToolExecutor(registre).executer(
        "outil_demo", {"formation_id": 12}, contexte_interdit
    )

    assert resultat.statut is StatutOutil.REFUSE


def test_arguments_invalides(registre, contexte):
    resultat = ToolExecutor(registre).executer(
        "outil_demo", {"formation_id": "invalide"}, contexte
    )

    assert resultat.statut is StatutOutil.ARGUMENTS_INVALIDES


def test_exception_handler_convertie_en_erreur(contexte):
    def handler_erreur(ctx, args):
        raise RuntimeError("Erreur interne sensible")

    registre = ToolRegistry()
    registre.enregistrer(creer_spec(handler=handler_erreur))

    resultat = ToolExecutor(registre).executer(
        "outil_demo", {"formation_id": 12}, contexte
    )

    assert resultat.statut is StatutOutil.ERREUR
    assert "Erreur interne sensible" not in (resultat.message or "")


def test_resultat_handler_invalide(contexte):
    def handler_invalide(ctx, args):
        return {"resultat": "incorrect"}

    registre = ToolRegistry()
    registre.enregistrer(creer_spec(handler=handler_invalide))

    resultat = ToolExecutor(registre).executer(
        "outil_demo", {"formation_id": 12}, contexte
    )

    assert resultat.statut is StatutOutil.ERREUR


# def test_action_officielle_exige_confirmation(contexte):
#     registre = ToolRegistry()
#     registre.enregistrer(
#         creer_spec(niveau=NiveauAction.OFFICIELLE)
#     )

#     resultat = ToolExecutor(registre).executer(
#         "outil_demo", {"formation_id": 12}, contexte
#     )

#     assert resultat.statut is StatutOutil.CONFIRMATION_REQUISE
#     assert resultat.message is not None
@pytest.mark.parametrize(
    "niveau",
    [
        NiveauAction.ECRITURE_REVERSIBLE,
        NiveauAction.OFFICIELLE,
    ],
)
def test_action_modifiant_donnees_exige_confirmation(contexte, niveau):
    registre = ToolRegistry()
    registre.enregistrer(
        creer_spec(niveau=niveau)
    )

    resultat = ToolExecutor(registre).executer(
        "outil_demo",
        {"formation_id": 12},
        contexte,
    )

    assert resultat.statut is StatutOutil.CONFIRMATION_REQUISE
    assert resultat.message is not None