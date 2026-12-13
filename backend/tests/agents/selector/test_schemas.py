
import pytest
from pydantic import ValidationError

from app.agents.selector.schemas import ToolPlan


def test_plan_outil_valide():
    plan = ToolPlan(
        decision="outil",
        outil="consulter_tarifs",
        arguments={"formation": "informatique"},
    )

    assert plan.decision == "outil"
    assert plan.outil == "consulter_tarifs"


def test_plan_aucun_valide():
    plan = ToolPlan(
        decision="aucun",
        raison="Salutation simple.",
    )

    assert plan.decision == "aucun"


def test_plan_clarification_valide():
    plan = ToolPlan(
        decision="clarification",
        question_clarification="Quelle formation vous intéresse ?",
    )

    assert plan.decision == "clarification"


def test_outil_obligatoire():
    with pytest.raises(ValidationError):
        ToolPlan(decision="outil")


def test_nom_outil_vide_refuse():
    with pytest.raises(ValidationError):
        ToolPlan(
            decision="outil",
            outil="   ",
        )


def test_question_clarification_vide_refuse():
    with pytest.raises(ValidationError):
        ToolPlan(
            decision="clarification",
            question_clarification="   ",
        )


def test_aucun_ne_peut_contenir_un_outil():
    with pytest.raises(ValidationError):
        ToolPlan(
            decision="aucun",
            outil="consulter_tarifs",
        )


def test_clarification_ne_peut_pas_contenir_arguments():
    with pytest.raises(ValidationError):
        ToolPlan(
            decision="clarification",
            arguments={"formation": "informatique"},
            question_clarification="Quelle formation ?",
        )


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        ToolPlan(
            decision="aucun",
            champ_inconnu="valeur",
        )
