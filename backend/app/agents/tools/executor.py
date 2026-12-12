"""Exécution sécurisée des outils métier (SA-62)."""

from __future__ import annotations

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


class ToolExecutor:
    """Valide les autorisations et exécute un outil enregistré."""

    def __init__(self, registre: ToolRegistry) -> None:
        self.registre = registre

    def executer(
        self,
        nom: str,
        arguments: dict[str, Any],
        contexte: ToolContext,
    ) -> ToolResult:
        debut = perf_counter()

        def echec(statut: StatutOutil, message: str) -> ToolResult:
            return ToolResult.echec(nom, statut, message)

        # 1. Vérifier l'existence de l'outil.
        spec = self.registre.get(nom)
        if spec is None:
            return echec(StatutOutil.REFUSE, "Outil inconnu.")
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
        if spec.necessite_confirmation:
            return echec(
                StatutOutil.CONFIRMATION_REQUISE,
                "Cette action nécessite un mécanisme de confirmation.",
            )

        if spec.niveau != NiveauAction.LECTURE:
            return echec(
                StatutOutil.REFUSE,
                "Seules les actions en lecture seule sont autorisées.",
            )

        # 4. Valider les arguments.
        try:
            entree = spec.schema_entree.model_validate(arguments)
        except ValidationError:
            return echec(
                StatutOutil.ARGUMENTS_INVALIDES,
                "Les paramètres fournis sont invalides.",
            )

        # 5. Exécuter le handler.
        try:
            resultat = spec.handler(contexte, entree)
        except Exception:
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

        duree_ms = int((perf_counter() - debut) * 1000)
        resultat.duree_ms = duree_ms

        # 7. Signaler un dépassement du budget de temps.
        if duree_ms > spec.timeout_s * 1000:
            return ToolResult.echec(
                nom,
                StatutOutil.TIMEOUT,
                "Le temps maximal d'exécution a été dépassé.",
            )

        return resultat
