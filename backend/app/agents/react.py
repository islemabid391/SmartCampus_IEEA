"""Boucle unique d'outils, bornée (architecture, révision 2, §5.5).

Pensée → Action (un outil) → Observation, répétée jusqu'à pouvoir répondre.
Toutes les questions passent par cette boucle : le router unique (agents/decision.py)
fixe le nombre d'étapes (1 pour une question simple, plusieurs pour une question composée).

Bornes appliquées par le code, jamais par le prompt :
- au plus `max_etapes` étapes (3 par défaut) et `timeout_s` secondes ;
- uniquement les outils du registre fourni (lecture, filtrés par la configuration SA-67) ;
- chaque proposition passe par le ToolExecutor (rôle, workflow, schéma, journal) ;
- le même outil avec les mêmes arguments n'est jamais appelé deux fois ;
- arrêt anticipé dès que tous les besoins détectés par le router niveau 2 sont couverts.

La boucle ne rédige pas la réponse : le chat fait ensuite UN appel LLM avec toutes
les observations.
"""

import json
import logging
from dataclasses import dataclass, field
from time import perf_counter

from app.agents.mode_router import (
    BESOIN_ADMISSION,
    BESOIN_CATALOGUE,
    BESOIN_DETAILS,
    BESOIN_ORIENTATION,
    BESOIN_PASSERELLES,
    BESOIN_TARIFS,
)
from app.agents.orchestrator import OrchestrationResult
from app.agents.selector.schemas import ToolPlan
from app.agents.selector.selector import ToolSelector
from app.agents.tools.base import StatutOutil, ToolContext, ToolResult
from app.agents.tools.executor import ToolExecutor

logger = logging.getLogger(__name__)

# Besoin couvert par chaque outil quand il renvoie des données (statut ok).
BESOIN_DE_L_OUTIL: dict[str, str] = {
    "recommander_formations": BESOIN_ORIENTATION,
    "consulter_tarifs": BESOIN_TARIFS,
    "consulter_conditions_admission": BESOIN_ADMISSION,
    "consulter_passerelles": BESOIN_PASSERELLES,
    "lister_formations": BESOIN_CATALOGUE,
    "consulter_formation": BESOIN_DETAILS,
    "consulter_programme": BESOIN_DETAILS,
}

# Raisons d'arrêt (journalisées).
ARRET_TERMINE = "terminer"            # le sélecteur estime avoir assez d'informations
ARRET_BESOINS_COUVERTS = "besoins_couverts"
ARRET_MAX_ETAPES = "max_etapes"
ARRET_TEMPS = "temps_depasse"
ARRET_REPETITION = "repetition"
ARRET_CLARIFICATION = "clarification"
ARRET_ERREUR = "erreur"


@dataclass
class ReActEtape:
    """Une étape de la boucle : l'action choisie et son observation."""

    numero: int
    plan: ToolPlan
    resultat: ToolResult | None = None
    duree_ms: int = 0

    def resume(self) -> dict:
        """Version courte et sans donnée personnelle, pour le journal."""
        return {
            "numero": self.numero,
            "decision": self.plan.decision,
            "outil": self.plan.outil,
            "statut": self.resultat.statut.value if self.resultat else None,
            "duree_ms": self.duree_ms,
        }


@dataclass
class ReActResultat:
    """Trace complète d'une boucle ReAct."""

    etapes: list[ReActEtape] = field(default_factory=list)
    raison_arret: str = ARRET_TERMINE
    besoins: frozenset[str] = frozenset()
    besoins_couverts: frozenset[str] = frozenset()
    clarification: ToolPlan | None = None    # question à poser si l'agent manque d'une information

    def orchestrations(self) -> list[OrchestrationResult]:
        """Les étapes au format du mode direct (pour réutiliser la préparation des contextes)."""
        resultats = [
            OrchestrationResult(plan=e.plan, resultat=e.resultat)
            for e in self.etapes
            if e.plan.decision == "outil" and (e.resultat is None or e.resultat.utilisable)
        ]
        if self.clarification is not None and not any(
                e.resultat is not None and e.resultat.utilisable for e in self.etapes):
            resultats.append(OrchestrationResult(plan=self.clarification))
        return resultats


    def journal(self) -> dict:
        return {
            "raison_arret": self.raison_arret,
            "besoins": sorted(self.besoins),
            "besoins_couverts": sorted(self.besoins_couverts),
            "etapes": [e.resume() for e in self.etapes],
        }


def _empreinte(plan: ToolPlan) -> str:
    return f"{plan.outil}:{json.dumps(plan.arguments, sort_keys=True, ensure_ascii=False)}"


def observation_pour_llm(etape: ReActEtape, max_chars: int = 700) -> dict:
    """Observation transmise au sélecteur pour choisir l'étape suivante (tronquée)."""
    resultat = etape.resultat
    donnees = json.dumps(resultat.donnees, ensure_ascii=False, default=str) if resultat and resultat.donnees else ""
    return {
        "etape": etape.numero,
        "outil": etape.plan.outil,
        "arguments": etape.plan.arguments,
        "statut": resultat.statut.value if resultat else None,
        "message": resultat.message if resultat else None,
        "donnees": donnees[:max_chars],
    }


class ReActLoop:
    """Boucle bornée : le sélecteur choisit chaque action, l'exécuteur la contrôle et l'exécute."""

    def __init__(self, selector: ToolSelector, executor: ToolExecutor,
                 max_etapes: int = 3, timeout_s: float = 45.0):
        if max_etapes < 1:
            raise ValueError("max_etapes doit être au moins 1.")
        self.selector = selector
        self.executor = executor
        self.max_etapes = max_etapes
        self.timeout_s = timeout_s

    def executer(self, question: str, contexte: ToolContext,
                 besoins: frozenset[str] = frozenset()) -> ReActResultat:
        debut = perf_counter()
        trace = ReActResultat(besoins=frozenset(besoins))
        couverts: set[str] = set()
        deja_appeles: set[str] = set()

        for numero in range(1, self.max_etapes + 1):
            if numero > 1 and perf_counter() - debut > self.timeout_s:
                trace.raison_arret = ARRET_TEMPS
                break

            # Arrêt anticipé : tout ce qui était demandé est couvert.
            if besoins and set(besoins) <= couverts:
                trace.raison_arret = ARRET_BESOINS_COUVERTS
                break

            # 1. Pensée + choix de l'action (règles puis LLM, dans le sélecteur).
            try:
                plan = self._choisir(numero, question, contexte, trace.etapes,
                                     set(besoins) - couverts)
            except Exception as erreur:   # LLM indisponible, plan invalide...
                logger.warning("ReAct : sélection impossible à l'étape %s (%s).",
                               numero, type(erreur).__name__)
                trace.raison_arret = ARRET_ERREUR
                break

            if plan.decision == "clarification":
                trace.clarification = plan
                trace.raison_arret = ARRET_CLARIFICATION
                break
            if plan.decision == "aucun":
                trace.raison_arret = ARRET_TERMINE
                break

            empreinte = _empreinte(plan)
            if empreinte in deja_appeles:
                trace.raison_arret = ARRET_REPETITION
                break
            deja_appeles.add(empreinte)

            # 2. Action : l'exécuteur contrôle rôle, workflow, schéma, puis journalise.
            debut_etape = perf_counter()
            resultat = self.executor.executer(nom=plan.outil, arguments=plan.arguments,
                                              contexte=contexte)
            etape = ReActEtape(numero, plan, resultat, int((perf_counter() - debut_etape) * 1000))
            trace.etapes.append(etape)

            # 3. Observation : un outil qui a renvoyé des données couvre son besoin.
            if resultat.statut is StatutOutil.OK and plan.outil in BESOIN_DE_L_OUTIL:
                couverts.add(BESOIN_DE_L_OUTIL[plan.outil])

            # Une question est nécessaire (ex. profil incomplet, formation ambiguë) : on s'arrête.
            if resultat.statut is StatutOutil.CLARIFICATION_REQUISE:
                trace.raison_arret = ARRET_CLARIFICATION
                break
        else:
            trace.raison_arret = (ARRET_BESOINS_COUVERTS if besoins and set(besoins) <= couverts
                                  else ARRET_MAX_ETAPES)

        trace.besoins_couverts = frozenset(couverts)
        return trace

    def _choisir(self, numero: int, question: str, contexte: ToolContext,
                 etapes: list[ReActEtape], besoins_restants: set[str]) -> ToolPlan:
        if numero == 1:
            # Première étape : exactement comme le mode direct (règles, puis LLM).
            return self.selector.selectionner(question=question, role=contexte.role,
                                              workflow=contexte.workflow)
        return self.selector.selectionner_suivant(
            question=question,
            role=contexte.role,
            workflow=contexte.workflow,
            observations=[observation_pour_llm(e) for e in etapes],
            besoins_restants=sorted(besoins_restants),
        )