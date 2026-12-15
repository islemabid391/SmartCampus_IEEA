from unittest.mock import Mock, patch

import pytest

from app.agents.router import (
    DossierSnapshot,
    EtapeDossier,
    Intent,
    IntentResult,
    WorkflowId,
)
from app.agents.supervisor import AgentSupervisor


def creer_classifier(intent, confidence=0.95):
    classifier = Mock()
    classifier.classer.return_value = IntentResult(
        intent=intent,
        confidence=confidence,
    )
    return classifier


def creer_snapshot(etape, champs_manquants=None, formation_id=None):
    return DossierSnapshot(
        etape=etape,
        champs_profil_manquants=champs_manquants or [],
        formation_choisie_id=formation_id,
    )


class TestAgentSupervisor:

    def test_visiteur_question_programme(self):
        db = Mock()
        classifier = creer_classifier(Intent.QUESTION_PROGRAMME)

        resultat = AgentSupervisor(db, classifier).traiter(
            "Quel est le programme de génie logiciel ?"
        )

        assert resultat.decision.workflow == WorkflowId.RAG
        assert resultat.intent.intent == Intent.QUESTION_PROGRAMME
        assert resultat.dossier.etape == EtapeDossier.PROFIL_INCOMPLET

        # Un visiteur ne provoque aucune lecture du dossier candidat.
        db.execute.assert_not_called()

    def test_visiteur_demande_orientation(self):
        db = Mock()
        classifier = creer_classifier(Intent.DEMANDE_ORIENTATION)

        resultat = AgentSupervisor(db, classifier).traiter(
            "Aidez-moi à choisir une formation."
        )

        assert resultat.decision.workflow == WorkflowId.PROFIL
        assert resultat.decision.raison == "profil_incomplet"
        # SA-66 : diplôme, niveau, domaine et objectif
        assert resultat.dossier.champs_profil_manquants == [
            "niveau_scolaire", "section_bac", "centres_interet", "objectif_professionnel"]

    def test_candidat_authentifie_profil_incomplet(self):
        db = Mock()
        classifier = creer_classifier(Intent.DEMANDE_ORIENTATION)

        snapshot = creer_snapshot(
            EtapeDossier.PROFIL_INCOMPLET,
            champs_manquants=["moyenne", "objectif_professionnel"],
        )

        with patch(
            "app.agents.supervisor.BusinessStateManager"
        ) as manager_classe:
            manager = manager_classe.return_value
            manager.construire_snapshot.return_value = snapshot

            resultat = AgentSupervisor(db, classifier).traiter(
                "Je cherche une orientation.",
                utilisateur_id=42,
            )

        manager.construire_snapshot.assert_called_once_with(42)
        assert resultat.decision.workflow == WorkflowId.PROFIL

    def test_candidat_authentifie_profil_complet(self):
        db = Mock()
        classifier = creer_classifier(Intent.DEMANDE_ORIENTATION)

        snapshot = creer_snapshot(EtapeDossier.PROFIL_OK)

        with patch(
            "app.agents.supervisor.BusinessStateManager"
        ) as manager_classe:
            manager_classe.return_value.construire_snapshot.return_value = snapshot

            resultat = AgentSupervisor(db, classifier).traiter(
                "Je cherche une orientation.",
                utilisateur_id=42,
                # SA-66 : le profil vient de la conversation, pas du compte
                memoire={
                    "niveau_scolaire": "Terminale",
                    "section_bac": "Mathématiques",
                    "centres_interet": ["Informatique"],
                    "objectif_professionnel": "Licence",
                },
            )

        assert resultat.decision.workflow == WorkflowId.ORIENTATION

    def test_preinscription_sans_formation_choisie(self):
        db = Mock()
        classifier = creer_classifier(Intent.PREINSCRIRE)

        snapshot = creer_snapshot(EtapeDossier.PROFIL_OK)

        with patch(
            "app.agents.supervisor.BusinessStateManager"
        ) as manager_classe:
            manager_classe.return_value.construire_snapshot.return_value = snapshot

            resultat = AgentSupervisor(db, classifier).traiter(
                "Je souhaite me préinscrire.",
                utilisateur_id=42,
            )

        # SA-76 : la préinscription est accompagnée en admission ; l'outil demande la formation.
        assert resultat.decision.workflow == WorkflowId.ADMISSION
        assert resultat.decision.raison == "preinscription"

    def test_preinscription_avec_formation_choisie(self):
        db = Mock()
        classifier = creer_classifier(Intent.PREINSCRIRE)

        snapshot = creer_snapshot(
            EtapeDossier.FORMATION_CHOISIE,
            formation_id=12,
        )

        with patch(
            "app.agents.supervisor.BusinessStateManager"
        ) as manager_classe:
            manager_classe.return_value.construire_snapshot.return_value = snapshot

            resultat = AgentSupervisor(db, classifier).traiter(
                "Je souhaite me préinscrire.",
                utilisateur_id=42,
            )

        assert resultat.decision.workflow == WorkflowId.ADMISSION

    def test_intention_incertaine(self):
        db = Mock()
        classifier = creer_classifier(
            Intent.INCERTAIN,
            confidence=0.0,
        )

        resultat = AgentSupervisor(db, classifier).traiter(
            "Je ne sais pas."
        )

        assert resultat.decision.workflow == WorkflowId.CLARIFICATION
        assert resultat.decision.raison == "confiance_basse"

    def test_identifiant_invalide_refuse_par_business_state(self):
        db = Mock()
        classifier = creer_classifier(Intent.DEMANDE_ORIENTATION)

        with patch(
            "app.agents.supervisor.BusinessStateManager"
        ) as manager_classe:
            manager_classe.return_value.construire_snapshot.side_effect = (
                ValueError("utilisateur_id doit être positif.")
            )

            with pytest.raises(ValueError):
                AgentSupervisor(db, classifier).traiter(
                    "Je cherche une orientation.",
                    utilisateur_id=0,
                )