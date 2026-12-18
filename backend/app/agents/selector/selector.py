
import json

from pydantic import ValidationError

from app.agents.selector.schemas import ToolPlan
from app.agents.selector.rules import selection_par_regles
from app.agents.selector.prompts import SYSTEM_PROMPT_REACT, SYSTEM_PROMPT_SELECTOR

from app.agents.tools.registry import ToolRegistry
from app.services import llm_service


class SelectionInvalide(Exception):
    """Le plan proposé par le LLM est invalide."""


class ToolSelector:

    def __init__(self, registre: ToolRegistry):
        self.registre = registre

    def selectionner(
        self,
        question: str,
        role: str,
        workflow: str,
    ) -> ToolPlan:

        question = question.strip()

        if not question:
            return ToolPlan(
                decision="clarification",
                raison="Question vide.",
                question_clarification=(
                    "Pouvez-vous préciser votre demande ?"
                ),
            )

        # 1. Essayer les règles sans appel LLM
        plan = selection_par_regles(question)

        if plan is not None:
            try:
                return self._valider_plan(
                    plan=plan,
                    role=role,
                    workflow=workflow,
                )
            except SelectionInvalide:
                # SA-66 : l'outil de la règle n'est pas autorisé dans ce workflow
                # (ex. recommandation demandée pendant une question de programme) :
                # le LLM choisit parmi les outils autorisés.
                pass

        # 2. Récupérer les outils autorisés
        catalogue = self.registre.catalogue_pour_llm(
            role=role,
            workflow=workflow,
        )

        # 3. Construire le message envoyé au LLM
        message = {
            "role": "user",
            "content": json.dumps(
                {
                    "question": question,
                    "role": role,
                    "workflow": workflow,
                    "outils_disponibles": catalogue,
                },
                ensure_ascii=False,
            ),
        }

        # 4. Appeler le client LLM existant
        reponse = llm_service.appeler_llm(
            [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT_SELECTOR,
                },
                message,
            ],
            format_json=True,
        )
        if reponse.tronquee:
            raise SelectionInvalide("La réponse du LLM est tronquée.")

        # 5. Parser la réponse JSON
        try:
            donnees = json.loads(reponse.texte)
            plan = ToolPlan.model_validate(donnees)

        except (json.JSONDecodeError, ValidationError, TypeError) as erreur:
            raise SelectionInvalide(
                "Le LLM a produit un plan JSON invalide."
            ) from erreur

        # 6. Vérifier le registre et les arguments
        return self._valider_plan(
            plan=plan,
            role=role,
            workflow=workflow,
        )

    
    def selectionner_suivant(
        self,
        question: str,
        role: str,
        workflow: str,
        observations: list[dict],
        besoins_restants: list[str],
    ) -> ToolPlan:
        """Boucle ReAct : choisit l'action suivante à partir des observations déjà obtenues.

        "aucun" signifie que les informations suffisent (fin de la boucle).
        """
        catalogue = self.registre.catalogue_pour_llm(role=role, workflow=workflow)
        message = {
            "role": "user",
            "content": json.dumps(
                {
                    "question": question.strip(),
                    "role": role,
                    "workflow": workflow,
                    "outils_disponibles": catalogue,
                    "informations_deja_obtenues": observations,
                    "besoins_restants": besoins_restants,
                },
                ensure_ascii=False,
                default=str,
            ),
        }
        reponse = llm_service.appeler_llm(
            [{"role": "system", "content": SYSTEM_PROMPT_REACT}, message], format_json=True
        )
        if reponse.tronquee:
            raise SelectionInvalide("La réponse du LLM est tronquée.")
        try:
            plan = ToolPlan.model_validate(json.loads(reponse.texte))
        except (json.JSONDecodeError, ValidationError, TypeError) as erreur:
            raise SelectionInvalide("Le LLM a produit un plan JSON invalide.") from erreur

        return self._valider_plan(plan=plan, role=role, workflow=workflow)
    
    def _valider_plan(
        self,
        plan: ToolPlan,
        role: str,
        workflow: str,
    ) -> ToolPlan:

        # Pas d'outil à exécuter
        if plan.decision != "outil":
            return plan

        # L'outil doit exister
        spec = self.registre.get(plan.outil)

        if spec is None:
            raise SelectionInvalide(
                f"Outil inconnu : {plan.outil}"
            )

        # Vérifier les permissions
        disponibles = self.registre.disponibles(
            role=role,
            workflow=workflow,
        )

        noms_autorises = {outil.nom for outil in disponibles}

        if plan.outil not in noms_autorises:
            raise SelectionInvalide(
                "Outil non autorisé pour ce rôle ou workflow."
            )

        # Valider les arguments avec le vrai schéma métier
        try:
            arguments_valides = spec.schema_entree.model_validate(
                plan.arguments
            )

        except ValidationError as erreur:
            raise SelectionInvalide(
                "Les arguments de l'outil sont invalides."
            ) from erreur

        # Retourner les arguments normalisés
        return plan.model_copy(
            update={
                "arguments": arguments_valides.model_dump(
                    exclude_none=True
                )
            }
        )
