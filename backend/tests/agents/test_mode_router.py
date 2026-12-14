"""Tests du router niveau 2 : mode direct ou ReAct (architecture révision 2, §5.4)."""

import pytest

from app.agents.mode_router import (
    BESOIN_ADMISSION,
    BESOIN_CATALOGUE,
    BESOIN_ORIENTATION,
    BESOIN_PASSERELLES,
    BESOIN_TARIFS,
    WORKFLOWS_REACT,
    ModeExecution,
    choisir_mode,
    detecter_besoins,
)
from app.agents.router import RouteDecision, WorkflowId


def decision(workflow):
    return RouteDecision(workflow, "test")


# ----------------------------------------------------------------------------- besoins

@pytest.mark.parametrize(
    "question, attendus",
    [
        ("Combien coûte la licence informatique à l'IIT ?", {BESOIN_TARIFS}),
        ("Quelles sont les conditions d'admission en prépa ?", {BESOIN_ADMISSION}),
        ("Quelles formations proposez-vous ?", {BESOIN_CATALOGUE}),
        ("Je veux changer de filière, quelles passerelles ?", {BESOIN_PASSERELLES}),
        ("Quelle formation me convient ?", {BESOIN_ORIENTATION}),
        ("ch7al flous el licence info", {BESOIN_TARIFS}),
        ("tensa7ni b chnowa nakra", {BESOIN_ORIENTATION}),
        (
            "J'ai un bac info avec 14, qu'est-ce que je peux faire à l'IIT et combien ça coûte ?",
            {BESOIN_ORIENTATION, BESOIN_TARIFS},
        ),
        (
            "Les conditions d'admission et les frais de la licence informatique ?",
            {BESOIN_ADMISSION, BESOIN_TARIFS},
        ),
    ],
)
def test_detecter_besoins(question, attendus):
    assert detecter_besoins(question) == attendus


def test_le_profil_ne_compte_pas_comme_demande_d_admission():
    # « bac » et « moyenne » décrivent le candidat, pas une question sur l'admission.
    assert BESOIN_ADMISSION not in detecter_besoins("J'ai un bac math avec une moyenne de 13")


def test_formation_au_singulier_n_est_pas_une_demande_de_catalogue():
    assert detecter_besoins("Le prix de la formation licence info ?") == {BESOIN_TARIFS}

def test_verbe_durer_compte_comme_detail_de_formation():
    # Trouvé par l'évaluation (CMP-03) : « combien dure » doit être reconnu comme « durée ».
    assert detecter_besoins("Combien dure la licence mécatronique et combien elle coûte ?") == {
        "details_formation", BESOIN_TARIFS}

def test_question_vide():
    assert detecter_besoins("") == frozenset()
    assert detecter_besoins(None) == frozenset()


# ----------------------------------------------------------------------------- mode

def test_question_simple_reste_en_mode_direct():
    resultat = choisir_mode(decision(WorkflowId.RAG), "Combien coûte la licence info ?")
    assert resultat.mode is ModeExecution.DIRECT
    assert resultat.raison == "besoin_unique"


def test_question_composee_passe_en_react():
    resultat = choisir_mode(
        decision(WorkflowId.RAG),
        "Les conditions d'admission et les frais de la licence informatique ?",
    )
    assert resultat.mode is ModeExecution.REACT
    assert resultat.raison == "question_composee"
    assert resultat.besoins == {BESOIN_ADMISSION, BESOIN_TARIFS}


def test_orientation_avec_detail_passe_en_react():
    # Le mot « oriente » est absent, mais le workflow orientation compte comme un besoin.
    resultat = choisir_mode(decision(WorkflowId.ORIENTATION), "J'ai un bac info avec 14, et le prix ?")
    assert resultat.mode is ModeExecution.REACT
    assert resultat.besoins == {BESOIN_ORIENTATION, BESOIN_TARIFS}


def test_orientation_seule_reste_en_mode_direct():
    resultat = choisir_mode(decision(WorkflowId.ORIENTATION), "Quelle formation me convient ?")
    assert resultat.mode is ModeExecution.DIRECT


def test_rag_insuffisant_passe_en_react():
    resultat = choisir_mode(decision(WorkflowId.RAG), "Le règlement des absences ?", rag_insuffisant=True)
    assert resultat.mode is ModeExecution.REACT
    assert resultat.raison == "rag_insuffisant"


@pytest.mark.parametrize(
    "workflow",
    [w for w in WorkflowId if w not in WORKFLOWS_REACT],
)
def test_workflows_sans_react_restent_directs(workflow):
    # Admission, suivi, profil, clarification, hors sujet : jamais de ReAct,
    # même pour une question composée ou un RAG insuffisant.
    resultat = choisir_mode(
        decision(workflow),
        "Les conditions d'admission et les frais de la licence informatique ?",
        rag_insuffisant=True,
    )
    assert resultat.mode is ModeExecution.DIRECT
    assert resultat.raison == "workflow_sans_react"


def test_react_desactive_force_le_mode_direct():
    resultat = choisir_mode(
        decision(WorkflowId.RAG),
        "Les conditions d'admission et les frais de la licence informatique ?",
        react_actif=False,
    )
    assert resultat.mode is ModeExecution.DIRECT
    assert resultat.raison == "react_desactive"


def test_fonction_pure_meme_entree_meme_sortie():
    question = "Les conditions d'admission et les frais de la licence informatique ?"
    assert choisir_mode(decision(WorkflowId.RAG), question) == choisir_mode(decision(WorkflowId.RAG), question)