
"""Exécution sécurisée des outils métier (SA-62 / SA-63)."""

from __future__ import annotations

import logging
from time import perf_counter
from typing import Any

from pydantic import ValidationError

from app.agents.tools.base import (
    NiveauAction,
    StatutOutil,
    ToolContext,
    ToolResult,
)
from app.agents.tools.registry import ToolRegistry
from app.services.audit_service import journaliser


logger = logging.getLogger(__name__)


class ToolExecutor:
    """Valide, exécute et journalise les appels aux outils métier."""

    def __init__(self, registre: ToolRegistry) -> None:
        self.registre = registre

    def executer(
        self,
        nom: str,
        arguments: dict[str, Any],
        contexte: ToolContext,
    ) -> ToolResult:
        debut = perf_counter()

        def finaliser(resultat: ToolResult) -> ToolResult:
            """Ajoute la durée et journalise le résultat sans bloquer l'appel."""
            duree_ms = int((perf_counter() - debut) * 1000)
            resultat.duree_ms = duree_ms

            # Les tests unitaires peuvent utiliser db=None.
            if contexte.db is not None:
                try:
                    journaliser(
                        contexte.db,
                        trace_id=contexte.trace_id,
                        evenement="execution_outil",
                        outil=nom,
                        statut=resultat.statut.value,
                        utilisateur_id=contexte.utilisateur_id,
                        conversation_id=contexte.conversation_id,
                        duree_ms=duree_ms,
                        details={
                            "workflow": contexte.workflow,
                            "role": contexte.role,
                        },
                    )
                except Exception:
                    # L'audit ne doit jamais empêcher le traitement métier.
                    logger.exception(
                        "Erreur inattendue pendant la journalisation "
                        "de l'outil %s.",
                        nom,
                    )

            return resultat

        def echec(statut: StatutOutil, message: str) -> ToolResult:
            return finaliser(
                ToolResult.echec(nom, statut, message)
            )

        # 1. Vérifier l'existence de l'outil.
        spec = self.registre.get(nom)

        if spec is None:
            return echec(
                StatutOutil.REFUSE,
                "Outil inconnu.",
            )

        # 2. Vérifier le rôle et le workflow.
        autorises = self.registre.disponibles(
            role=contexte.role,
            workflow=contexte.workflow,
            niveau_max=NiveauAction.OFFICIELLE,
        )

        if spec not in autorises:
            return echec(
                StatutOutil.REFUSE,
                "Outil non autorisé pour ce rôle ou ce workflow.",
            )

        # 3. Bloquer les actions qui ne sont pas en lecture seule.
        #    Exception (SA-76) : un outil « préparation seulement » n'écrit rien dans le dossier ;
        #    il alimente une action en attente que seul le candidat peut confirmer par l'API.
        if spec.necessite_confirmation and not spec.prepare_seulement:
            return echec(
                StatutOutil.CONFIRMATION_REQUISE,
                "Cette action nécessite un mécanisme de confirmation.",
            )

        if spec.niveau != NiveauAction.LECTURE and not spec.prepare_seulement:
            return echec(
                StatutOutil.REFUSE,
                "Seules les actions en lecture seule sont autorisées.",
            )

        # 4. Valider les arguments fournis par le LLM.
        try:
            entree = spec.schema_entree.model_validate(arguments)

        except ValidationError:
            return echec(
                StatutOutil.ARGUMENTS_INVALIDES,
                "Les paramètres fournis sont invalides.",
            )

        # 5. Exécuter le handler métier.
        try:
            resultat = spec.handler(contexte, entree)

        except Exception:
            logger.exception(
                "Erreur interne pendant l'exécution de l'outil %s.",
                nom,
            )
            return echec(
                StatutOutil.ERREUR,
                "Une erreur interne est survenue pendant l'exécution.",
            )

        # 6. Vérifier le contrat de sortie.
        if not isinstance(resultat, ToolResult):
            return echec(
                StatutOutil.ERREUR,
                "Le handler a retourné un résultat invalide.",
            )

        # 7. Vérifier le budget de temps.
        duree_ms = int((perf_counter() - debut) * 1000)

        if duree_ms > spec.timeout_s * 1000:
            return echec(
                StatutOutil.TIMEOUT,
                "Le temps maximal d'exécution a été dépassé.",
            )

        return finaliser(resultat)
