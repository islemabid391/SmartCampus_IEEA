import pytest

from app.agents.router import (
    AGENTS_INTENT_THRESHOLD,
    DossierSnapshot,
    EtapeDossier,
    Intent,
    IntentResult,
    RouteDecision,
    WorkflowId,
    route,
)


ETAPES = list(EtapeDossier)
INTENTIONS = list(Intent)


def creer_intention(intent, confidence=0.9):
    return IntentResult(
        intent=intent,
        confidence=confidence,
    )


def creer_dossier(
    etape,
    champs_manquants=None,
    formation_id=None,
):
    return DossierSnapshot(
        etape=etape,
        champs_profil_manquants=champs_manquants or [],
        formation_choisie_id=formation_id,
    )


@pytest.mark.parametrize("intent", INTENTIONS)
@pytest.mark.parametrize("etape", ETAPES)
def test_toutes_les_combinaisons_intention_etape(intent, etape):
    """Vérifie que les 120 combinaisons produisent une décision valide."""

    resultat = route(
        creer_intention(intent),
        creer_dossier(etape),
    )

    assert isinstance(resultat, RouteDecision)
    assert isinstance(resultat.workflow, WorkflowId)
    assert resultat.raison


@pytest.mark.parametrize(
    ("intent", "workflow"),
    [
        (Intent.QUESTION_PROGRAMME, WorkflowId.RAG),
        (Intent.DONNER_INFO_PROFIL, WorkflowId.PROFIL),
        (Intent.SALUTATION, WorkflowId.CLARIFICATION),
        (Intent.HORS_SUJET, WorkflowId.HORS_SUJET),
    ],
)
def test_intentions_directes(intent, workflow):
    resultat = route(
        creer_intention(intent),
        creer_dossier(EtapeDossier.PROFIL_OK),
    )

    assert resultat.workflow == workflow


@pytest.mark.parametrize(
    "intent",
    [Intent.DEMANDE_ORIENTATION, Intent.COMPARER],
)
def test_orientation_avec_profil_incomplet(intent):
    resultat = route(
        creer_intention(intent),
        creer_dossier(
            EtapeDossier.PROFIL_INCOMPLET,
            champs_manquants=["moyenne", "objectif_professionnel"],
        ),
    )

    assert resultat.workflow == WorkflowId.PROFIL
    assert resultat.raison == "profil_incomplet"


@pytest.mark.parametrize(
    "intent",
    [Intent.DEMANDE_ORIENTATION, Intent.COMPARER],
)
def test_orientation_avec_profil_complet(intent):
    resultat = route(
        creer_intention(intent),
        creer_dossier(EtapeDossier.PROFIL_OK),
    )

    assert resultat.workflow == WorkflowId.ORIENTATION


def test_preinscription_sans_formation_choisie():
    resultat = route(
        creer_intention(Intent.PREINSCRIRE),
        creer_dossier(EtapeDossier.SHORTLIST_PRETE),
    )

    # SA-76 : la préinscription est accompagnée en admission ; l'outil demande la formation si besoin.
    assert resultat.workflow == WorkflowId.ADMISSION
    assert resultat.raison == "preinscription"


def test_preinscription_avec_formation_choisie():
    resultat = route(
        creer_intention(Intent.PREINSCRIRE),
        creer_dossier(
            EtapeDossier.FORMATION_CHOISIE,
            formation_id=12,
        ),
    )

    assert resultat.workflow == WorkflowId.ADMISSION


@pytest.mark.parametrize(
    "etape",
    [
        EtapeDossier.PREINSCRIPTION_CONFIRMEE,
        EtapeDossier.QCM_EN_COURS,
        EtapeDossier.QCM_TERMINE,
        EtapeDossier.RDV_PROPOSE,
        EtapeDossier.RDV_CONFIRME,
        EtapeDossier.ENTRETIEN_REALISE,
    ],
)
def test_qcm_avec_preinscription_confirmee(etape):
    resultat = route(
        creer_intention(Intent.PASSER_QCM),
        creer_dossier(etape),
    )

    assert resultat.workflow == WorkflowId.ADMISSION
    assert resultat.raison == "preinscription_confirmee"
    assert resultat.mode is None


@pytest.mark.parametrize(
    "etape",
    [
        EtapeDossier.PROFIL_INCOMPLET,
        EtapeDossier.PROFIL_OK,
        EtapeDossier.SHORTLIST_PRETE,
        EtapeDossier.FORMATION_CHOISIE,
        EtapeDossier.PREINSCRIPTION_BROUILLON,
        EtapeDossier.ABANDONNE,
    ],
)
def test_qcm_sans_preinscription_confirmee(etape):
    resultat = route(
        creer_intention(Intent.PASSER_QCM),
        creer_dossier(etape),
    )

    assert resultat.workflow == WorkflowId.ADMISSION
    assert resultat.raison == "preinscription_non_confirmee"
    assert resultat.mode == "explication_etape_manquante"


def test_rdv_apres_qcm_termine():
    resultat = route(
        creer_intention(Intent.DEMANDE_RDV),
        creer_dossier(EtapeDossier.QCM_TERMINE),
    )

    assert resultat.workflow == WorkflowId.SUIVI
    assert resultat.raison == "qcm_termine"


@pytest.mark.parametrize(
    "etape",
    [etape for etape in ETAPES if etape not in {
        EtapeDossier.QCM_TERMINE,
        EtapeDossier.RDV_PROPOSE,
        EtapeDossier.RDV_CONFIRME,
        EtapeDossier.ENTRETIEN_REALISE,
    }],
)
def test_rdv_avant_qcm_termine(etape):
    resultat = route(
        creer_intention(Intent.DEMANDE_RDV),
        creer_dossier(etape),
    )

    assert resultat.workflow == WorkflowId.ADMISSION
    assert resultat.raison == "qcm_non_termine"


def test_intention_incertAine():
    resultat = route(
        creer_intention(Intent.INCERTAIN),
        creer_dossier(EtapeDossier.PROFIL_OK),
    )

    assert resultat.workflow == WorkflowId.CLARIFICATION
    assert resultat.raison == "confiance_basse"


def test_confiance_inferieure_au_seuil():
    resultat = route(
        creer_intention(Intent.QUESTION_PROGRAMME, confidence=0.59),
        creer_dossier(EtapeDossier.PROFIL_OK),
    )

    assert resultat.workflow == WorkflowId.CLARIFICATION


def test_confiance_egale_au_seuil():
    resultat = route(
        creer_intention(
            Intent.QUESTION_PROGRAMME,
            confidence=AGENTS_INTENT_THRESHOLD,
        ),
        creer_dossier(EtapeDossier.PROFIL_OK),
    )

    assert resultat.workflow == WorkflowId.RAG


@pytest.mark.parametrize("seuil", [-0.1, 1.1])
def test_seuil_invalide(seuil):
    with pytest.raises(ValueError):
        route(
            creer_intention(Intent.QUESTION_PROGRAMME),
            creer_dossier(EtapeDossier.PROFIL_OK),
            seuil=seuil,
        )

