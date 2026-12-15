"""Contrat d'un outil métier (SA-62, étape 1).

Un outil est une fonction métier typée que l'agent peut demander d'exécuter.

Règles non négociables :
- l'identité (candidat, rôle, session) vient du contexte authentifié, jamais des
  arguments produits par le LLM ;
- un outil de niveau 2 (action officielle) ne s'exécute jamais directement
  (cycle préparer / confirmer / exécuter, voir SA-63) ;
- la sortie est toujours un ToolResult typé, même en cas d'erreur.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class NiveauAction(IntEnum):
    """Niveau de risque d'un outil (voir ARCHITECTURE_AGENTIQUE.md, section 8)."""

    LECTURE = 0
    ECRITURE_REVERSIBLE = 1
    OFFICIELLE = 2


class StatutOutil(StrEnum):
    OK = "ok"
    VIDE = "vide"                      # exécuté correctement, aucun résultat
    REFUSE = "refuse"                  # rôle, workflow ou niveau non autorisé
    CLARIFICATION_REQUISE = "clarification_requise"  # demande ambiguë : poser une question
    ARGUMENTS_INVALIDES = "arguments_invalides"
    TIMEOUT = "timeout"
    ERREUR = "erreur"
    CONFIRMATION_REQUISE = "confirmation_requise"


# Champs d'identité ou d'infrastructure : fournis par le backend, jamais par le LLM.
IDENTITE_INTERDITE = frozenset(
    {
        "candidat_id",
        "utilisateur_id",
        "user_id",
        "role",
        "session_id",
        "conversation_id",
        "db",
        "auth",
    }
)

_NOM_VALIDE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
_DESCRIPTION_MAX = 300


class OutilEntree(BaseModel):
    """Classe de base des arguments d'un outil : tout champ inconnu est refusé."""

    model_config = ConfigDict(extra="forbid")


class SourceRef(BaseModel):
    """Référence vers la donnée officielle utilisée (pour citer la source)."""

    type: str                  # ex. "condition_admission", "tarif", "formation"
    id: int
    libelle: str | None = None


class ToolResult(BaseModel):
    """Enveloppe de sortie commune à tous les outils."""

    outil: str
    statut: StatutOutil
    donnees: dict[str, Any] | list[Any] | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    message: str | None = None  # raison courte, sans donnée personnelle
    duree_ms: int = 0

    @property
    def utilisable(self) -> bool:
        """Vrai si le résultat peut servir à formuler une réponse factuelle."""
        return self.statut is StatutOutil.OK

    @classmethod
    def ok(cls, outil: str, donnees: dict[str, Any] | list[Any],
           sources: list[SourceRef] | None = None) -> ToolResult:
        return cls(outil=outil, statut=StatutOutil.OK, donnees=donnees, sources=sources or [])

    @classmethod
    def vide(cls, outil: str, message: str) -> ToolResult:
        return cls(outil=outil, statut=StatutOutil.VIDE, message=message)

    @classmethod
    def clarification(cls, outil: str, candidats: list[dict[str, Any]], message: str) -> ToolResult:
        """Plusieurs réponses possibles : la suite de la réponse doit poser une question."""
        return cls(
            outil=outil,
            statut=StatutOutil.CLARIFICATION_REQUISE,
            donnees={"candidats": candidats},
            message=message,
        )

    @classmethod
    def echec(cls, outil: str, statut: StatutOutil, message: str) -> ToolResult:
        return cls(outil=outil, statut=statut, message=message)


@dataclass(frozen=True)
class ToolContext:
    """Contexte injecté par le backend à chaque appel d'outil.

    Il ne fait jamais partie de AgentState (la session SQLAlchemy n'est pas sérialisable).
    """

    db: Any
    role: str
    utilisateur_id: int | None
    candidat_id: int | None
    session_id: int | None          # identifiant interne de SessionVisiteur
    conversation_id: int | None
    workflow: str
    trace_id: str


ToolHandler = Callable[[ToolContext, Any], ToolResult]


@dataclass(frozen=True)
class ToolSpec:
    """Déclaration d'un outil. Une spécification invalide ne peut pas être créée."""

    nom: str
    description: str                 # QUAND utiliser l'outil (lu par le sélecteur LLM)
    exemples: tuple[str, ...]        # formulations typiques (fr, tunisien, arabizi)
    schema_entree: type[OutilEntree]
    niveau: NiveauAction
    roles_autorises: frozenset[str]
    workflows: frozenset[str]        # workflows autorisés à appeler cet outil
    timeout_s: float
    handler: ToolHandler
    # SA-76 : outil de niveau 2 qui se contente de PRÉPARER une action (collecte + récapitulatif).
    # Il ne modifie aucun dossier ; l'exécution réelle passe par la confirmation du candidat (API).
    prepare_seulement: bool = False

    def __post_init__(self) -> None:
        if not _NOM_VALIDE.match(self.nom):
            raise ValueError(f"Nom d'outil invalide : {self.nom!r} (snake_case, 3 à 41 caractères).")
        if not self.description.strip() or len(self.description) > _DESCRIPTION_MAX:
            raise ValueError(f"{self.nom} : description requise, {_DESCRIPTION_MAX} caractères au plus.")
        if not self.exemples:
            raise ValueError(f"{self.nom} : au moins un exemple de formulation est requis.")
        if not self.roles_autorises:
            raise ValueError(f"{self.nom} : au moins un rôle autorisé est requis.")
        if not self.workflows:
            raise ValueError(f"{self.nom} : au moins un workflow autorisé est requis.")
        if self.timeout_s <= 0:
            raise ValueError(f"{self.nom} : timeout strictement positif requis.")
        _verifier_schema(self.nom, self.schema_entree)
        if self.prepare_seulement and self.niveau != NiveauAction.OFFICIELLE:
            raise ValueError(f"{self.nom} : un outil de préparation est de niveau 2 (officielle).")

    @property
    def necessite_confirmation(self) -> bool:
        """Toute action qui modifie les données nécessite une confirmation."""
        return self.niveau >= NiveauAction.ECRITURE_REVERSIBLE

def _verifier_schema(nom: str, schema: Any) -> None:
    """Vérifie que le schéma d'entrée respecte le contrat des outils."""
    if not (isinstance(schema, type) and issubclass(schema, OutilEntree)):
        raise ValueError(
            f"{nom} : le schéma d'entrée doit hériter de OutilEntree."
        )

    interdits = IDENTITE_INTERDITE & set(schema.model_fields)

    if interdits:
        raise ValueError(
            f"{nom} : champs d'identité interdits dans les arguments "
            f"du LLM : {sorted(interdits)}."
        )

    for champ, info in schema.model_fields.items():
        if not info.description:
            raise ValueError(
                f"{nom} : le paramètre {champ!r} doit avoir une description."
            )