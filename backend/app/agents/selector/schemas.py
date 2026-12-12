
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class ToolPlan(BaseModel):
    """Décision structurée proposée par le sélecteur."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["outil", "aucun", "clarification"]

    outil: str | None = None

    arguments: dict[str, Any] = Field(default_factory=dict)

    raison: str = Field(default="", max_length=300)

    question_clarification: str | None = Field(
        default=None,
        max_length=500,
    )

    @field_validator("outil")
    @classmethod
    def valider_nom_outil(cls, valeur: str | None) -> str | None:
        if valeur is not None:
            valeur = valeur.strip()
            if not valeur:
                raise ValueError("Le nom de l'outil ne peut pas être vide.")
        return valeur

    @field_validator("question_clarification")
    @classmethod
    def valider_question(
        cls,
        valeur: str | None,
    ) -> str | None:
        if valeur is not None:
            valeur = valeur.strip()
            if not valeur:
                raise ValueError(
                    "La question de clarification ne peut pas être vide."
                )
        return valeur

    @model_validator(mode="after")
    def verifier_coherence(self):
        if self.decision == "outil":
            if not self.outil:
                raise ValueError("Le nom de l'outil est obligatoire.")

            if self.question_clarification is not None:
                raise ValueError(
                    "Un plan d'outil ne doit pas contenir de clarification."
                )

        elif self.decision == "aucun":
            if self.outil is not None or self.arguments:
                raise ValueError(
                    "La décision aucun ne doit pas contenir d'outil "
                    "ni d'arguments."
                )

            if self.question_clarification is not None:
                raise ValueError(
                    "La décision aucun ne doit pas contenir de question."
                )

        elif self.decision == "clarification":
            if self.outil is not None or self.arguments:
                raise ValueError(
                    "Une clarification ne doit pas sélectionner d'outil "
                    "ni contenir d'arguments."
                )

            if not self.question_clarification:
                raise ValueError(
                    "Une question de clarification est obligatoire."
                )

        return self
