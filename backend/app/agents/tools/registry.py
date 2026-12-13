"""Registre des outils disponibles (SA-62, étape 1).

Le registre est la seule source de vérité sur ce que l'agent peut faire.
Il filtre les outils par rôle et par workflow avant de les montrer au LLM :
moins d'outils visibles, c'est moins d'erreurs de sélection avec un petit modèle.
"""

from __future__ import annotations

from typing import Any

from app.agents.tools.base import NiveauAction, OutilEntree, ToolSpec

# Un petit modèle choisit mal au-delà de quelques outils : garde-fou de conception.
MAX_OUTILS_VISIBLES = 6


class OutilDejaEnregistre(ValueError):
    """Un outil portant ce nom existe déjà."""


class ToolRegistry:
    def __init__(self) -> None:
        self._outils: dict[str, ToolSpec] = {}

    def enregistrer(self, spec: ToolSpec) -> None:
        if spec.nom in self._outils:
            raise OutilDejaEnregistre(f"Outil déjà enregistré : {spec.nom}")
        self._outils[spec.nom] = spec

    def get(self, nom: str) -> ToolSpec | None:
        return self._outils.get(nom)

    def noms(self) -> list[str]:
        return sorted(self._outils)

    def __len__(self) -> int:
        return len(self._outils)

    def __contains__(self, nom: object) -> bool:
        return nom in self._outils

    def disponibles(
        self,
        *,
        role: str,
        workflow: str,
        niveau_max: NiveauAction = NiveauAction.OFFICIELLE,
    ) -> list[ToolSpec]:
        """Outils que ce rôle peut utiliser dans ce workflow, triés par nom."""
        retenus = [
            spec
            for spec in self._outils.values()
            if role in spec.roles_autorises
            and workflow in spec.workflows
            and spec.niveau <= niveau_max
        ]
        return sorted(retenus, key=lambda spec: spec.nom)

    def catalogue_pour_llm(self, *, role: str, workflow: str) -> list[dict[str, Any]]:
        """Description compacte des outils visibles, à insérer dans le prompt du sélecteur."""
        specs = self.disponibles(role=role, workflow=workflow)
        if len(specs) > MAX_OUTILS_VISIBLES:
            raise ValueError(
                f"Trop d'outils visibles pour {workflow!r} ({len(specs)} > {MAX_OUTILS_VISIBLES}) : "
                "restreindre la liste autorisée du workflow."
            )
        return [
            {
                "nom": spec.nom,
                "description": spec.description,
                "exemples": list(spec.exemples),
                "parametres": schema_compact(spec.schema_entree),
            }
            for spec in specs
        ]


def schema_compact(modele: type[OutilEntree]) -> dict[str, dict[str, Any]]:
    """Schéma des arguments réduit à l'essentiel : type, description, obligatoire, valeurs."""
    schema = modele.model_json_schema()
    obligatoires = set(schema.get("required", []))
    compact: dict[str, dict[str, Any]] = {}
    for champ, prop in schema.get("properties", {}).items():
        propre = _sans_null(prop)
        entree: dict[str, Any] = {
            "type": propre.get("type", "string"),
            "description": prop.get("description", ""),
            "obligatoire": champ in obligatoires,
        }
        if "enum" in propre:
            entree["valeurs"] = propre["enum"]
        compact[champ] = entree
    return compact


def _sans_null(prop: dict[str, Any]) -> dict[str, Any]:
    """Pour un champ optionnel (anyOf avec null), retourne la variante non nulle."""
    for variante in prop.get("anyOf", []):
        if variante.get("type") != "null":
            return variante
    return prop
