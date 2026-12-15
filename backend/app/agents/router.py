from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Intent(StrEnum):
    QUESTION_PROGRAMME = "question_programme"
    DONNER_INFO_PROFIL = "donner_info_profil"
    DEMANDE_ORIENTATION = "demande_orientation"
    COMPARER = "comparer"
    PREINSCRIRE = "preinscrire"
    PASSER_QCM = "passer_qcm"
    DEMANDE_RDV = "demande_rdv"
    SALUTATION = "salutation"
    HORS_SUJET = "hors_sujet"
    INCERTAIN = "incertain"


class EtapeDossier(StrEnum):
    PROFIL_INCOMPLET = "profil_incomplet"
    PROFIL_OK = "profil_ok"
    SHORTLIST_PRETE = "shortlist_prete"
    FORMATION_CHOISIE = "formation_choisie"
    PREINSCRIPTION_BROUILLON = "preinscription_brouillon"
    PREINSCRIPTION_CONFIRMEE = "preinscription_confirmee"
    QCM_EN_COURS = "qcm_en_cours"
    QCM_TERMINE = "qcm_termine"
    RDV_PROPOSE = "rdv_propose"
    RDV_CONFIRME = "rdv_confirme"
    ENTRETIEN_REALISE = "entretien_realise"
    ABANDONNE = "abandonne"


class WorkflowId(StrEnum):
    PROFIL = "profil"
    ORIENTATION = "orientation"
    RAG = "rag"
    ADMISSION = "admission"
    SUIVI = "suivi"
    CLARIFICATION = "clarification"
    HORS_SUJET = "hors_sujet"



class ProfilePatch(BaseModel):
    """Informations du profil explicitement communiquées par le candidat."""

    model_config = ConfigDict(extra="forbid")

    niveau_scolaire: str | None = None
    section_bac: str | None = None
    moyenne: float | None = Field(default=None, ge=0, le=20)
    matieres_preferees: list[str] | None = None
    centres_interet: list[str] | None = None
    objectif_professionnel: str | None = None
    contraintes: str | None = None

class IntentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Intent
    confidence: float = Field(ge=0, le=1)
    profile_patch: ProfilePatch | None = None
    reformulation_fr: str | None = None


class DossierSnapshot(BaseModel):
    etape: EtapeDossier
    champs_profil_manquants: list[str] = Field(default_factory=list)
    formation_choisie_id: int | None = None
    preinscription_statut: str | None = None
    qcm_statut: str | None = None
    rdv_statut: str | None = None
    derniere_activite_utc: datetime | None = None
    # SA-76 : démarche (préinscription ou rendez-vous) en cours de collecte ou de confirmation
    demarche_en_cours: str | None = None


@dataclass(frozen=True)
class RouteDecision:
    workflow: WorkflowId
    raison: str
    mode: str | None = None


AGENTS_INTENT_THRESHOLD = 0.6

# Intentions qui interrompent une démarche en cours (la démarche reste en attente, sans être annulée).
INTENTIONS_HORS_DEMARCHE = frozenset({
    Intent.QUESTION_PROGRAMME, Intent.DEMANDE_ORIENTATION, Intent.COMPARER, Intent.HORS_SUJET,
})


_ETAPES_PREINSCRIPTION_CONFIRmee = {
    EtapeDossier.PREINSCRIPTION_CONFIRMEE,
    EtapeDossier.QCM_EN_COURS,
    EtapeDossier.QCM_TERMINE,
    EtapeDossier.RDV_PROPOSE,
    EtapeDossier.RDV_CONFIRME,
    EtapeDossier.ENTRETIEN_REALISE,
}


def route(
    intent: IntentResult,
    dossier: DossierSnapshot,
    seuil: float = AGENTS_INTENT_THRESHOLD,
) -> RouteDecision:
    """Détermine le workflow cible sans accès à la base ni appel LLM."""

    if not 0 <= seuil <= 1:
        raise ValueError("Le seuil doit être compris entre 0 et 1.")

    # SA-76 : pendant une démarche en cours, une réponse courte (« 14.5 », « le 2 ») n'est pas une
    # question de programme : elle poursuit la démarche. Les vraies questions gardent leur workflow.
    if dossier.demarche_en_cours and intent.intent not in INTENTIONS_HORS_DEMARCHE:
        return RouteDecision(WorkflowId.ADMISSION, "demarche_en_cours")

    if intent.intent == Intent.INCERTAIN or intent.confidence < seuil:
        return RouteDecision(
            WorkflowId.CLARIFICATION,
            "confiance_basse",
        )

    match intent.intent:
        case Intent.QUESTION_PROGRAMME:
            return RouteDecision(
                WorkflowId.RAG,
                "question_programme",
            )

        case Intent.DONNER_INFO_PROFIL:
            return RouteDecision(
                WorkflowId.PROFIL,
                "info_profil",
            )

        case Intent.DEMANDE_ORIENTATION | Intent.COMPARER:
            if dossier.champs_profil_manquants:
                return RouteDecision(
                    WorkflowId.PROFIL,
                    "profil_incomplet",
                )

            return RouteDecision(
                WorkflowId.ORIENTATION,
                "orientation",
            )

        case Intent.PREINSCRIRE:
            # SA-76 : la préinscription est accompagnée dans le workflow d'admission ; si la
            # formation n'est pas encore précisée, l'outil la demande au candidat.
            return RouteDecision(
                WorkflowId.ADMISSION,
                "preinscription",
            )

        case Intent.PASSER_QCM:
            if dossier.etape in _ETAPES_PREINSCRIPTION_CONFIRmee:
                return RouteDecision(
                    WorkflowId.ADMISSION,
                    "preinscription_confirmee",
                )

            return RouteDecision(
                WorkflowId.ADMISSION,
                "preinscription_non_confirmee",
                mode="explication_etape_manquante",
            )

        case Intent.DEMANDE_RDV:
            if dossier.etape in {
                EtapeDossier.QCM_TERMINE,
                EtapeDossier.RDV_PROPOSE,
                EtapeDossier.RDV_CONFIRME,
                EtapeDossier.ENTRETIEN_REALISE,
            }:
                return RouteDecision(
                    WorkflowId.SUIVI,
                    "qcm_termine",
                )

            return RouteDecision(
                WorkflowId.ADMISSION,
                "qcm_non_termine",
            )

        case Intent.SALUTATION:
            return RouteDecision(
                WorkflowId.CLARIFICATION,
                "salutation",
            )

        case Intent.HORS_SUJET:
            return RouteDecision(
                WorkflowId.HORS_SUJET,
                "hors_sujet",
            )

        case _:
            return RouteDecision(
                WorkflowId.CLARIFICATION,
                "intention_non_prise_en_charge",
            )

