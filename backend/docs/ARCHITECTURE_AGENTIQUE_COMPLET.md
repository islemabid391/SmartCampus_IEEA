# Architecture agentique — SmartCampus AI

> **Document de référence (SA-61).** Emplacement conseillé dans le dépôt : `backend/docs/ARCHITECTURE_AGENTIQUE.md`.
> **Statut :** révision 3 : Router + boucle ReAct bornée + vérification de fraîcheur · **Dernière mise à jour :** 2026-12-14
> **Révision 3 :** les documents indexés pouvant être obsolètes, une **vérification de fraîcheur** en deux couches est ajoutée : veille planifiée des sites officiels (§12.5) et vérification ciblée des informations volatiles dans le chat (§7.5). La comparaison est déterministe ; aucun agent LLM supplémentaire n’est introduit.
> **Révision 2 :** suite à la recommandation de l’encadrant, le superviseur devient un **router à deux niveaux** (workflow, puis mode d’exécution) et une **boucle ReAct bornée** est ajoutée pour les demandes complexes (§5.4 et §5.5). Le cœur de la révision 1 (workflows, règles métier, actions contrôlées) est inchangé.
> **Périmètre :** orchestration de l’assistant d’orientation (conversation, profil, orientation, RAG, préinscription et QCM, suivi).
> Les blocs de code sont des **squelettes de contrat** à adapter, pas du code testé.

## Sommaire

1. [Principes directeurs](#1-principes-directeurs)
2. [Vue d’ensemble](#2-vue-densemble)
3. [Structure du code](#3-structure-du-code)
4. [Contrat d’état : `AgentState`](#4-contrat-détat--agentstate)
5. [Superviseur, Router et boucle ReAct bornée](#5-superviseur-router-et-boucle-react-bornée)
6. [Workflows spécialisés](#6-workflows-spécialisés)
7. [Workflow RAG](#7-workflow-rag)
8. [Actions métier et `interrupt()`](#8-actions-métier-et-interrupt)
9. [Mémoire et persistance](#9-mémoire-et-persistance)
10. [Budget LLM et performance](#10-budget-llm-et-performance)
11. [Gestion linguistique](#11-gestion-linguistique)
12. [Suivi asynchrone](#12-suivi-asynchrone)
13. [Garde-fous](#13-garde-fous)
14. [Sécurité et données personnelles](#14-sécurité-et-données-personnelles)
15. [Observabilité et évaluation](#15-observabilité-et-évaluation)
16. [Intégration dans le backend existant](#16-intégration-dans-le-backend-existant)
17. [Plan de mise en œuvre](#17-plan-de-mise-en-œuvre)
18. [Décisions ouvertes](#18-décisions-ouvertes)

---

## 1. Principes directeurs

| # | Principe | Conséquence concrète |
|---|---|---|
| P1 | **Le code pilote, le LLM assiste.** | Le LLM comprend, extrait, explique et rédige. Il ne choisit ni les étapes du processus ni les actions officielles. Dans la boucle ReAct, il peut seulement **proposer** l’outil de lecture suivant ; le code valide chaque proposition (§5.5). |
| P2 | **Aucune transition métier décidée par le LLM.** | `WorkflowRouter` est une fonction Python pure, testable exhaustivement. |
| P3 | **Trois mémoires séparées.** | Checkpointer (exécution), PostgreSQL (métier), pgvector (documents). |
| P4 | **Toute action officielle se fait en trois temps.** | Préparer, confirmer (`interrupt`), exécuter. Aucun effet de bord avant `interrupt`. |
| P5 | **L’identité ne vient jamais du LLM.** | `candidat_id`, rôle et cibles viennent du JWT et de la base. |
| P6 | **Garde-fous en code, indépendants du prompt.** | Citations, chiffres, promesses et permissions sont vérifiés après génération. |
| P7 | **Budget : 2 appels LLM par message typique, 3 maximum en mode direct, 5 maximum en mode ReAct.** | Règles en Python, LLM seulement pour comprendre, extraire, proposer un outil et générer. La boucle ReAct est limitée à 3 étapes. |
| P8 | **Indépendant du fournisseur de modèle.** | Réutiliser `llm_service` (API compatible OpenAI : Ollama local ou Groq). |
| P9 | **Dégradation gracieuse.** | Si le graphe échoue, repli sur le chat simple existant avec message honnête. |
| P10 | **Tout est mesuré.** | Trace par tour, latence par nœud et par workflow, métriques d’évaluation en CI. |
| P11 | **Autonomie bornée.** | ReAct uniquement quand le router le décide, uniquement avec des outils de niveau 0 (lecture), avec un nombre d’étapes, un temps et des outils limités. |
| P12 | **Fraîcheur vérifiée, comparaison en code.** | Les informations volatiles (tarifs, dates, conditions) issues d’une source ancienne sont comparées au site officiel ; la comparaison est faite en Python, jamais par le LLM ; une divergence est signalée et validée par un humain. |

---

## 2. Vue d’ensemble

```mermaid
flowchart TD
    U["Candidat (texte ou audio)"] --> API["API FastAPI /chat"]
    API --> PRE["Prétraitement : STT + normalisation"]
    PRE --> IC["IntentClassifier"]
    IC --> BSM["BusinessStateManager"]
    BSM --> WR["WorkflowRouter<br/>niveau 1 : workflow"]
    WR -->|"orientation, programmes"| MR{"ModeRouter<br/>niveau 2 : direct ou ReAct ?"}

    WR -->|"confiance basse"| CLAR["Clarification"]
    WR -->|"profil"| PROF["Extraction + ProfileService"]
    MR -->|"direct : 1 outil"| ORI["OrientationWorkflow"]
    MR -->|"direct : 1 outil"| RAG["RAGWorkflow"]
    MR -->|"complexe ou RAG insuffisant"| REACT["Boucle ReAct bornée<br/>Pensée → Action → Observation<br/>max 3 étapes, outils de lecture"]
    REACT --> ORI
    REACT --> RAG
    WR -->|"admission"| ADM["AdmissionWorkflow"]
    WR -->|"suivi"| FUP["FollowUpWorkflow"]
    WR -->|"hors sujet"| HS["Réponse cadrée"]

    ADM -->|"action niveau 2"| CONF["interrupt : confirmation"]
    CONF --> EXE["Exécution contrôlée"]

    PROF --> GR["Garde-fous"]
    ORI --> GR
    RAG --> GR
    CLAR --> GR
    HS --> GR
    FUP --> GR
    ADM --> GR
    EXE --> GR
    REACT --> GR
    GR --> OUT["Réponse + état sauvegardé"]

    SCH["Scheduler"] --> FUPA["FollowUpWorkflow asynchrone"]
    FUPA --> EXE
```

**Lecture du schéma (révision 2).** Le router travaille en deux niveaux. Le **niveau 1** (`WorkflowRouter`) choisit le workflow métier, comme dans la révision 1. Le **niveau 2** (`ModeRouter`) choisit la façon de l’exécuter : en **mode direct** (au plus un outil, le chemin rapide) ou en **mode ReAct** (plusieurs outils de lecture enchaînés, pour les demandes complexes). Les workflows Admission et Suivi, qui préparent des actions officielles, ne passent jamais par ReAct.

### Mémoires

```mermaid
flowchart LR
    CP["Checkpointer LangGraph<br/>historique + état d'exécution"]
    PG["PostgreSQL métier<br/>profil, préinscription, QCM, rendez-vous, actions, audit"]
    VS["pgvector<br/>passages documentaires IIT / ISB"]
    G["Graphe"] --- CP
    G --- PG
    G --- VS
```

---

## 3. Structure du code

À créer dans le backend existant (FastAPI, SQLAlchemy sync, Alembic). Les services déjà présents (`llm_service`, `chat_service`, `memoire_service`, `quota_service`) sont conservés.

```text
backend/app/
├── agents/
│   ├── __init__.py
│   ├── runner.py                 # point d'entrée : run_turn(), resume_turn()
│   ├── graph.py                  # build_graph(checkpointer)
│   ├── state.py                  # AgentState + enums + modèles Pydantic
│   ├── supervisor/
│   │   ├── intent_classifier.py  # règles + 1 appel LLM structuré
│   │   ├── business_state.py     # BusinessStateManager -> DossierSnapshot
│   │   ├── router.py             # WorkflowRouter (niveau 1) + ModeRouter (niveau 2), fonctions pures
│   │   └── clarification.py
│   ├── react/                    # révision 2 : boucle ReAct bornée
│   │   ├── loop.py               # ReActLoop : pensée → action → observation, conditions d'arrêt
│   │   ├── schemas.py            # ReActStep, ReActTrace, ReActDecision (Pydantic)
│   │   ├── prompts.py            # consigne ReAct (sortie JSON, observations = données)
│   │   └── evaluation.py         # évaluer la suffisance des observations (score RAG, champs requis)
│   ├── workflows/
│   │   ├── profile.py            # extraction + ProfileService
│   │   ├── orientation.py        # OrientationWorkflow + scoring
│   │   ├── rag.py                # RAGWorkflow (sous-graphe)
│   │   ├── admission.py          # préinscription + QCM
│   │   └── followup.py           # FollowUpWorkflow (sync + async)
│   ├── nodes/
│   │   ├── preprocess.py         # STT, normalisation
│   │   ├── guardrails.py         # vérifications après génération
│   │   └── respond.py
│   ├── actions/
│   │   ├── service.py            # prepare / confirm / execute
│   │   ├── idempotency.py
│   │   ├── permissions.py
│   │   └── types.py              # TypeAction, niveaux, rôles autorisés
│   ├── rag/
│   │   ├── ingestion.py          # chunking + embeddings
│   │   ├── retriever.py          # vectoriel + plein texte + fusion
│   │   ├── ranker.py
│   │   └── citations.py          # validation des citations
│   ├── llm/
│   │   └── structured.py         # appeler_llm_json(messages, schema)
│   ├── scheduler/
│   │   ├── jobs.py
│   │   └── rules.py              # plafond, horaires, désabonnement
│   └── observability/
│       ├── tracing.py
│       └── metrics.py
├── services/                      # services métier existants + nouveaux
│   ├── profile_service.py         # nouveau
│   ├── orientation_scoring.py     # nouveau (Python pur)
│   ├── preinscription_service.py  # nouveau
│   ├── qcm_service.py             # nouveau
│   ├── rendezvous_service.py      # nouveau
│   └── email_service.py           # nouveau
└── api/v1/endpoints/
    ├── chat.py                    # existant : appelle agents.runner
    └── actions.py                 # nouveau : confirm / cancel
backend/tests/agents/              # tests unitaires et d'intégration
evaluation/agents/                 # jeux de données et scripts d'évaluation
```

**Conventions :** noms de domaine en français (comme l’existant : `appeler_llm`, `repondre`), noms de composants du superviseur en anglais (`IntentClassifier`, `WorkflowRouter`). Un workflow = un sous-graphe LangGraph + un service métier testable sans LLM.

---

## 4. Contrat d’état : `AgentState`

Règles :

- **Identifiants uniquement** : jamais d’objets ORM, de sessions SQLAlchemy ni de connexions dans l’état (il est sérialisé par le checkpointer).
- **Séparation** : le contexte conversationnel vit dans l’état ; les données métier sont **relues en base** à chaque tour par `BusinessStateManager`.
- **`auth` est en lecture seule** : injecté par la couche API, jamais modifié par un nœud ni par le LLM.
- Toute entrée et sortie de nœud est validée par Pydantic.

```python
from enum import StrEnum
from typing import Annotated
from pydantic import BaseModel, Field
from langgraph.graph.message import add_messages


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


class StatutAction(StrEnum):
    PREPAREE = "preparee"
    EN_ATTENTE_CONFIRMATION = "en_attente_confirmation"
    CONFIRMEE = "confirmee"
    EXECUTEE = "executee"
    ECHOUEE = "echouee"
    ANNULEE = "annulee"
    EXPIREE = "expiree"


class AuthContext(BaseModel, frozen=True):
    utilisateur_id: int | None = None
    candidat_id: int | None = None
    role: str                       # candidat, responsable_iit, responsable_isb, ...
    session_id: str | None = None   # visiteur anonyme


class RoutageState(BaseModel):
    intention: Intent | None = None
    confiance: float = 0.0
    workflow_cible: WorkflowId | None = None
    raison: str | None = None
    clarification_requise: bool = False


class RagState(BaseModel):
    passages_ids: list[int] = Field(default_factory=list)
    citations_validees: list[int] = Field(default_factory=list)
    fallback_utilise: bool = False


class ActionRef(BaseModel):
    action_id: int
    type: str
    statut: StatutAction


class AgentState(BaseModel):
    # identité (lecture seule)
    auth: AuthContext
    trace_id: str

    # contexte conversationnel
    messages: Annotated[list, add_messages] = Field(default_factory=list)
    texte_brut: str = ""
    texte_normalise: str | None = None
    langue_estimee: str | None = None   # indicatif, jamais utilisé pour router

    # routage
    routage: RoutageState = Field(default_factory=RoutageState)

    # références métier (identifiants, relus en base)
    etape_dossier: EtapeDossier | None = None
    profil_id: int | None = None
    preinscription_id: int | None = None
    formation_ids_shortlist: list[int] = Field(default_factory=list)

    # RAG et actions
    rag: RagState = Field(default_factory=RagState)
    actions_en_attente: list[ActionRef] = Field(default_factory=list)

    # sortie et pilotage
    reponse: str | None = None
    erreurs: list[str] = Field(default_factory=list)
    latences_ms: dict[str, int] = Field(default_factory=dict)
```

---

## 5. Superviseur, Router et boucle ReAct bornée

Quatre composants, quatre responsabilités ; aucun ne décide seul d’une transition métier.

| Composant | Responsabilité | Technique | Appel LLM |
|---|---|---|---|
| `IntentClassifier` | Comprendre l’intention (et extraire le profil en même temps) | Règles, sinon JSON validé avec score de confiance | 0 ou 1 |
| `BusinessStateManager` | Fournir l’état réel du dossier | Requêtes SQL | Non |
| `WorkflowRouter` | Choisir le workflow (router niveau 1) | Table de transitions en Python | Non |
| `ModeRouter` | Choisir le mode d’exécution : direct ou ReAct (router niveau 2) | Règles en Python sur l’intention, le workflow et la question | Non |

La boucle ReAct (§5.5) n’est pas un composant du superviseur : c’est un **mode d’exécution** des workflows de consultation, déclenché par le `ModeRouter`.

### 5.1 `IntentClassifier`

- Travaille sur `texte_normalise` (jamais sur la langue détectée).
- **Passe 1, règles** : salutations, mots-clés non ambigus.
- **Passe 2, LLM** : un seul appel en sortie JSON ; le texte utilisateur est traité comme une donnée, jamais comme une instruction.
- **Fusion** : le même appel peut renvoyer un `ProfilePatch` (champs de profil détectés), ce qui évite un appel d’extraction séparé.
- **Les confirmations d’actions ne passent pas par ce classifieur** : elles arrivent par l’endpoint dédié `POST /actions/{id}/confirm` (voir §8).

```python
class ProfilePatch(BaseModel):
    niveau_scolaire: str | None = None
    section_bac: str | None = None
    moyenne: float | None = Field(default=None, ge=0, le=20)
    matieres_preferees: list[str] | None = None
    centres_interet: list[str] | None = None
    objectif_professionnel: str | None = None
    contraintes: str | None = None


class IntentResult(BaseModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)
    profile_patch: ProfilePatch | None = None
    reformulation_fr: str | None = None   # utile pour le RAG (dialecte vers français)
```

Seuil initial `AGENTS_INTENT_THRESHOLD = 0.6` : **à calibrer** sur le jeu d’évaluation (§15). Sous le seuil, ou si `intent == INCERTAIN`, le routeur renvoie vers `CLARIFICATION`.

### 5.2 `BusinessStateManager`

Fonction qui lit PostgreSQL et renvoie un instantané ; aucune logique de génération.

```python
class DossierSnapshot(BaseModel):
    etape: EtapeDossier
    champs_profil_manquants: list[str]
    formation_choisie_id: int | None
    preinscription_statut: str | None
    qcm_statut: str | None
    rdv_statut: str | None
    derniere_activite_utc: datetime | None
```

| Étape dérivée | Règle de dérivation (en base) |
|---|---|
| `PROFIL_INCOMPLET` | Un champ obligatoire de `ProfilAcademique` manque (niveau, section du bac, moyenne, intérêts ou matières, objectif) |
| `PROFIL_OK` | Champs obligatoires présents, pas de shortlist |
| `SHORTLIST_PRETE` | Shortlist calculée, aucune formation choisie |
| `FORMATION_CHOISIE` | Formation choisie, pas de préinscription |
| `PREINSCRIPTION_BROUILLON` | `Preinscription.statut = brouillon` |
| `PREINSCRIPTION_CONFIRMEE` | Préinscription confirmée avec `consentement = true` |
| `QCM_EN_COURS` / `QCM_TERMINE` | Statut du QCM du candidat |
| `RDV_PROPOSE` / `RDV_CONFIRME` | Statut de `RendezVous` |
| `ENTRETIEN_REALISE` | Un `Entretien` existe |
| `ABANDONNE` | Inactivité au-delà du délai configuré |

### 5.3 `WorkflowRouter`

Fonction pure : mêmes entrées, même sortie. **Tests unitaires exhaustifs** sur toutes les combinaisons (intention × étape).

| Intention | Condition | Workflow |
|---|---|---|
| `QUESTION_PROGRAMME` | — | `RAG` |
| `DONNER_INFO_PROFIL` | — | `PROFIL` |
| `DEMANDE_ORIENTATION`, `COMPARER` | profil incomplet | `PROFIL` (questions sur les champs manquants) |
| `DEMANDE_ORIENTATION`, `COMPARER` | profil suffisant | `ORIENTATION` |
| `PREINSCRIRE` | aucune formation choisie | `ORIENTATION` |
| `PREINSCRIRE` | formation choisie | `ADMISSION` |
| `PASSER_QCM` | préinscription confirmée | `ADMISSION` |
| `PASSER_QCM` | préinscription non confirmée | `ADMISSION` en mode « explication de l’étape manquante » |
| `DEMANDE_RDV` | QCM terminé | `SUIVI` |
| `DEMANDE_RDV` | QCM non terminé | `ADMISSION` (guider vers le QCM) |
| `SALUTATION` | — | `CLARIFICATION` (accueil + première question) |
| `HORS_SUJET` | — | `HORS_SUJET` |
| `INCERTAIN` ou confiance < seuil | — | `CLARIFICATION` |

```python
def route(intent: IntentResult, dossier: DossierSnapshot, seuil: float) -> RouteDecision:
    if intent.intent is Intent.INCERTAIN or intent.confidence < seuil:
        return RouteDecision(WorkflowId.CLARIFICATION, "confiance_basse")
    match intent.intent:
        case Intent.QUESTION_PROGRAMME:
            return RouteDecision(WorkflowId.RAG, "question_programme")
        case Intent.DONNER_INFO_PROFIL:
            return RouteDecision(WorkflowId.PROFIL, "info_profil")
        case Intent.DEMANDE_ORIENTATION | Intent.COMPARER:
            cible = WorkflowId.PROFIL if dossier.champs_profil_manquants else WorkflowId.ORIENTATION
            return RouteDecision(cible, "orientation")
        # ... autres cas selon le tableau ci-dessus
```

### 5.4 Router à deux niveaux : workflow, puis mode d’exécution

Le router est le point de décision central. Il répond à deux questions successives, toutes deux en Python pur (mêmes entrées, même sortie, testable de façon exhaustive) :

1. **Niveau 1 (`WorkflowRouter`, §5.3) :** *quel parcours métier ?* Profil, Orientation, RAG, Admission, Suivi, Clarification, Hors sujet.
2. **Niveau 2 (`ModeRouter`) :** *comment l’exécuter ?* En **mode direct** ou en **mode ReAct**.

| Situation | Mode | Justification |
|---|---|---|
| Salutation, hors sujet, clarification | Direct (0 outil) | Aucune donnée à chercher. |
| Question à un seul besoin : « les formations de l’IIT ? », « le prix de la licence info ? » | Direct (1 outil) | Un outil suffit ; c’est le chemin le plus rapide. |
| Question **composée** : plusieurs besoins dans le même message (« quelles formations pour moi **et** combien ça coûte ? ») | **ReAct** | Plusieurs outils sont nécessaires, dans un ordre qui dépend des résultats. |
| Orientation qui demande ensuite des détails (tarifs, conditions, passerelles) | **ReAct** | La recommandation détermine quelles formations détailler. |
| RAG **insuffisant** en mode direct (aucun passage au-dessus du seuil, outil `vide`) | **ReAct** (une seule escalade) | Reformuler, essayer un outil du catalogue, puis le site officiel (liste blanche). |
| Workflows Admission et Suivi | **Jamais ReAct** | Ils préparent des actions de niveau 2 : le cycle `prepare → interrupt → execute` (§8) reste piloté par le code. |
| LLM indisponible, ou mode ReAct désactivé par configuration | Direct | Dégradation gracieuse (§10.5). |

```python
class ModeExecution(StrEnum):
    DIRECT = "direct"
    REACT = "react"


WORKFLOWS_REACT = frozenset({WorkflowId.ORIENTATION, WorkflowId.RAG})


def choisir_mode(decision: RouteDecision, intent: IntentResult, question: str,
                 rag_insuffisant: bool = False, react_actif: bool = True) -> ModeExecution:
    """Router niveau 2 : fonction pure, sans appel LLM."""
    if not react_actif or decision.workflow not in WORKFLOWS_REACT:
        return ModeExecution.DIRECT
    if rag_insuffisant:                                   # escalade après un mode direct infructueux
        return ModeExecution.REACT
    if nombre_de_besoins(question) >= 2:                  # « formations ET prix », « conditions ET passerelles »
        return ModeExecution.REACT
    if decision.workflow is WorkflowId.ORIENTATION and demande_details(question):
        return ModeExecution.REACT
    return ModeExecution.DIRECT
```

`nombre_de_besoins` et `demande_details` sont des règles déterministes (mots-clés et regex déjà utilisés par `selector/rules.py` : tarif, conditions, passerelles, durée, spécialités…). Le dialecte tunisien et l’arabizi sont couverts par la même normalisation que le reste du superviseur (§11).

### 5.5 Boucle ReAct bornée

ReAct (*Reason + Act*) fait alterner **pensée**, **action** (appel d’un outil) et **observation** (résultat de l’outil) jusqu’à pouvoir répondre. Dans SmartCampus AI, la boucle est **bornée** : elle réutilise le sélecteur, l’exécuteur, le registre d’outils et le journal existants, et n’ajoute aucun pouvoir d’action.

```mermaid
flowchart TD
    S["Entrée : question, workflow, rôle, profil (conversation)"] --> T["Pensée + choix de l'action<br/>(ToolSelector : règles, puis LLM)"]
    T -->|"outil proposé"| V{"ToolExecutor<br/>rôle, workflow, configuration SA-67,<br/>schéma des arguments, appel déjà fait ?"}
    V -->|"refusé"| O["Observation : refus (statut refuse)"]
    V -->|"autorisé"| X["Exécution de l'outil (lecture seule)"]
    X --> O2["Observation : données officielles + sources"]
    O --> E{"Évaluation en code<br/>besoins couverts ? étapes < 3 ?<br/>temps restant ?"}
    O2 --> E
    T -->|"terminer"| F["Réponse finale<br/>1 appel LLM, toutes les observations"]
    E -->|"oui : continuer"| T
    E -->|"non : arrêter"| F
    F --> G["Garde-fous + sources"]
    G -->|"aucune source fiable"| FB["Fallback : je ne peux pas confirmer"]
```

#### Contrat d’une étape et de la trace

```python
class ReActDecision(StrEnum):
    OUTIL = "outil"              # appeler un outil
    TERMINER = "terminer"        # les observations suffisent
    CLARIFIER = "clarifier"      # une information manque (ex. moyenne) : poser la question


class ReActStep(BaseModel):
    numero: int = Field(ge=1, le=3)
    pensee: str = Field(max_length=300)        # courte justification, journalisée, jamais affichée telle quelle
    decision: ReActDecision
    outil: str | None = None
    arguments: dict = Field(default_factory=dict)
    statut_observation: str | None = None      # ok, vide, refuse, clarification_requise...
    duree_ms: int = 0


class ReActTrace(BaseModel):
    trace_id: str
    etapes: list[ReActStep] = Field(default_factory=list)
    raison_arret: str      # terminer, max_etapes, temps_depasse, repetition, clarification, erreur
    appels_llm: int
```

#### Règles de la boucle (appliquées par le code, pas par le prompt)

| Règle | Valeur initiale | Raison |
|---|---|---|
| Nombre maximal d’étapes | **3** (`AGENT_REACT_MAX_ETAPES`) | Latence du modèle local (~10 s par appel, §10.2). |
| Temps maximal de la boucle | 45 s (`AGENT_REACT_TIMEOUT_S`) | Au-delà, réponse avec les observations déjà obtenues. |
| Outils autorisés | **Niveau 0 uniquement** (lecture), filtrés par rôle, workflow et configuration du responsable (SA-67) | La boucle ne peut rien créer, modifier ni envoyer. |
| Même outil avec les mêmes arguments | Interdit (dédoublonnage par empreinte `outil + arguments`) | Évite les boucles infinies. |
| Observation | Toujours traitée comme une **donnée**, jamais comme une instruction (§13.2) | Protection contre l’injection via documents ou pages web. |
| Identité et identifiants | Injectés par le backend (`candidat_id`, rôle) ; le LLM ne fournit que des arguments de recherche validés par schéma | P5. |
| Profil utilisé | Uniquement celui donné dans la conversation (règle SA-66) | Pas de fuite d’un autre compte. |
| Arrêt anticipé | Dès que les besoins détectés par le `ModeRouter` sont couverts par des observations `ok` | Économiser les appels. |
| Échec du LLM pendant la boucle | Arrêt immédiat, réponse avec les observations acquises, sinon fallback | P9. |
| Génération finale | **Un seul** appel LLM, avec toutes les observations et leurs sources | Les garde-fous (citations, chiffres) s’appliquent une seule fois. |

Le choix de l’étape suivante suit l’ordre « **règles, puis LLM** » déjà utilisé par `ToolSelector` : si une règle déterministe couvre le besoin restant (par exemple « prix » → `consulter_tarifs`), aucun appel LLM n’est fait pour cette étape.

#### Exemple de trace

Question : *« J’ai un bac info avec 14, qu’est-ce que je peux faire à l’IIT et combien ça coûte ? »*

| Étape | Pensée (résumé) | Action | Observation |
|---|---|---|---|
| — | `ModeRouter` : 2 besoins (orientation + prix) → mode ReAct | — | — |
| 1 | Il faut des formations adaptées au profil | `recommander_formations` (règle) | ok : licence informatique, cycle préparatoire |
| 2 | Le prix est demandé pour ces formations | `consulter_tarifs(formation = licence info)` (LLM) | ok : 4800 TND, 3 tranches, source catalogue |
| 3 | Les deux besoins sont couverts | `terminer` | arrêt anticipé |
| Fin | 1 appel LLM rédige la réponse avec les deux observations et leurs sources | | |

Appels LLM : classification (0 ou 1) + choix de l’étape 2 (1) + réponse finale (1) = **2 à 3 appels**.

#### ReAct et RAG correctif

Lorsque le RAG est insuffisant en mode direct, le `ModeRouter` relance le workflow en mode ReAct **une seule fois**. Les actions possibles, dans cet ordre de préférence :

1. **Reformuler** la requête RAG (synonymes, dialecte vers français) et relancer la recherche vectorielle ;
2. **Interroger un outil du catalogue officiel** (base structurée), plus fiable qu’un document ;
3. **Vérifier sur le site officiel** avec l’outil de lecture `verifier_site_officiel` (§7.5) : l’URL vient de la base (`source_url`), jamais du LLM ; liste blanche des domaines, délai court, cache, `robots.txt`, source activable par le responsable (SA-67) ;
4. **Comparer en code** les valeurs obtenues (montants, notes, dates) selon les règles du §7.5 ; une divergence est signalée dans la réponse, journalisée et transmise au responsable ;
5. Sans source fiable, **fallback** : l’assistant indique qu’il ne peut pas confirmer (§7.4).

#### Journalisation et observabilité

Chaque étape est enregistrée dans `journal_action` (événement `react_etape`, avec le `trace_id` du tour) : outil, statut, durée, raison d’arrêt. On peut ainsi **montrer comment l’agent a raisonné**, rejouer une trace et mesurer :

| Métrique | Cible initiale |
|---|---|
| Part des messages en mode ReAct | 10 à 25 % (sinon, revoir les règles du `ModeRouter`) |
| Étapes moyennes par boucle | ≤ 2,2 |
| Boucles arrêtées par `max_etapes` | < 10 % |
| Propositions d’outil refusées par l’exécuteur | < 5 % |
| Latence p95 en mode ReAct | ≤ 2 × latence p95 du mode direct |
| Réponses composées complètes (tous les besoins couverts) | ≥ 90 % sur le jeu d’évaluation |


---

## 6. Workflows spécialisés

Chaque workflow est un **sous-graphe** avec des entrées et sorties typées, un service métier testable sans LLM et un budget d’appels LLM explicite.

### 6.1 Profil (extraction + `ProfileService`)

| Étape | Qui | LLM |
|---|---|---|
| Extraire les champs (déjà fait par `IntentClassifier` si possible) | LLM | 0 (fusionné) |
| Valider (plages, types), fusionner dans `ProfilAcademique`, historiser | `ProfileService` | Non |
| Choisir la prochaine question (champ obligatoire manquant) | Python | Non |
| Formuler la question en langue naturelle | LLM | 1 |

Le candidat confirme un récapitulatif avant de passer à l’orientation.

### 6.2 `OrientationWorkflow`

- **Scoring en Python** (`orientation_scoring.py`), pondérations configurables par l’administrateur (« règles d’orientation ») :
  `score = Σ (poids_i × compatibilité_i)` sur : intérêts ↔ domaine, matières préférées ↔ matières du programme (`ProgrammeMatiere`), niveau et section ↔ `ConditionAdmission`, objectif professionnel ↔ débouchés, contraintes ↔ durée et tarif.
- **Filtres durs** : prérequis non satisfaits → formation écartée ou signalée avec `prerequis_manquants`.
- **Sortie** : 2 à 3 parcours avec score, avantages, prérequis, niveau de compatibilité.
- **LLM (1 appel)** : explique la shortlist **à partir des données structurées et des passages RAG uniquement**, ne promet rien et n’évalue pas les chances d’admission.
- Le candidat choisit ; le responsable académique peut confirmer ou ajuster hors chat.

### 6.3 `RAGWorkflow`

Voir [§7](#7-workflow-rag).

### 6.4 `AdmissionWorkflow`

```mermaid
flowchart LR
    A["Collecte des champs manquants"] --> B["Préparer l'action CONFIRMER_PREINSCRIPTION"]
    B --> C["interrupt : récapitulatif + consentement"]
    C -->|"confirmée"| D["Exécuter : préinscription créée"]
    C -->|"annulée"| X["Fin sans effet"]
    D --> E["Générer le QCM ciblé"]
    E --> F["Le candidat répond"]
    F --> G["Correction et score en Python"]
    G --> H["Synthèse pour le responsable d'entretien"]
```

- **QCM** : 1 appel LLM génère des questions en JSON (énoncé, 4 options, index de la bonne réponse, thème, difficulté). Le code **valide** (une seule bonne réponse, pas de doublons, nombre de questions) et **corrige** de façon déterministe. 1 appel LLM résume acquis, difficultés et motivations pour le responsable.
- Les modèles de QCM sont gérés par l’administrateur.

### 6.5 `FollowUpWorkflow`

- **Synchrone** : proposer un créneau autorisé (`RendezVousService`), préparer l’action `CREER_RENDEZ_VOUS`.
- **Asynchrone** : relances et rappels déclenchés par le scheduler (§12), avec règles de plafond, horaires et escalade vers un conseiller.

---

## 7. Workflow RAG

```mermaid
flowchart TD
    Q["Question + reformulation FR"] --> V["Recherche vectorielle pgvector"]
    Q --> T["Recherche plein texte PostgreSQL"]
    V --> F["Fusion des scores (RRF)"]
    T --> F
    F --> R["Classement des passages"]
    R --> P{"Score >= seuil ?"}
    P -->|"non, mode direct"| RE["Escalade ReAct (§5.5)<br/>reformuler, catalogue, site officiel, comparer"]
    RE -->|"source fiable trouvée"| G
    RE -->|"rien de fiable"| FB["Fallback : information non disponible"]
    P -->|"oui"| G["Génération avec chunk_id cités"]
    G --> C{"Citations valides ?"}
    C -->|"non"| FB
    C -->|"oui"| OUT["Réponse + sources"]
```

### 7.1 Ingestion (hors chat)

S’appuie sur les tables existantes `document`, `version_document`, `chunk_document`, `tache_synchronisation`.

1. Extraction du texte (`services/extraction`, déjà en place) puis découpage en passages (taille et recouvrement à calibrer).
2. Calcul des embeddings avec un modèle **multilingue** (candidats : `bge-m3`, `multilingual-e5`).
3. Écriture dans `chunk_document` : colonne `vecteur`, colonne `tsv` (plein texte), métadonnées (établissement, formation, version, page).
4. Seules les versions `est_courante = true` sont interrogées.

```sql
-- Migration Alembic dédiée (dimension à ajuster selon le modèle d'embedding)
CREATE EXTENSION IF NOT EXISTS vector;
ALTER TABLE chunk_document ADD COLUMN vecteur vector(1024);
ALTER TABLE chunk_document ADD COLUMN tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('french', texte)) STORED;
CREATE INDEX chunk_vecteur_hnsw ON chunk_document USING hnsw (vecteur vector_cosine_ops);
CREATE INDEX chunk_tsv_gin ON chunk_document USING gin (tsv);
```

### 7.2 Récupération et classement

| Paramètre | Valeur initiale | Remarque |
|---|---|---|
| `RAG_K_VECTEUR` | 20 | Candidats vectoriels |
| `RAG_K_TEXTE` | 20 | Candidats plein texte |
| `RAG_K_FINAL` | 5 | Passages transmis au LLM |
| `RAG_SCORE_MIN` | à calibrer | Sur le jeu d’évaluation, jamais « au hasard » |
| Fusion | RRF (Reciprocal Rank Fusion) | Simple et robuste |
| Reranker | Optionnel (cross-encoder) | Phase 2 si la latence le permet |

### 7.3 Génération et validation des citations

- Le prompt fournit les passages **avec leur identifiant** et exige une sortie JSON : `{"reponse": "...", "chunk_ids_utilises": [12, 40]}`.
- **Validation en code** (`rag/citations.py`) :
  1. chaque `chunk_id` cité appartient aux passages récupérés ;
  2. tout nombre, durée, montant ou date de la réponse figure dans au moins un passage cité ;
  3. la réponse n’est pas vide et reste dans le périmètre de la question.
- La réponse affichée mentionne la source (établissement, formation, document, version).

### 7.4 Fallback

Déclenché si aucun passage n’atteint le seuil **ou** si la validation échoue (après au plus une régénération) :

> « Je n’ai pas cette information officielle ici. Je vous invite à la confirmer auprès de l’administration de l’IIT, de l’ISA ou de l’ISB. En attendant, je peux vous aider à comparer les parcours selon vos objectifs. »

Le fallback est **journalisé** (question normalisée, scores) pour enrichir le corpus.

### 7.5 Fraîcheur des sources et vérification ciblée (révision 3)

**Problème.** Les passages indexés et le catalogue sont une photo prise à une date donnée (scraping SA-18, documents publiés SA-42). Si un tarif ou une date change sur le site officiel, l’assistant répondrait avec une information périmée.

**Décision.** La fraîcheur est assurée par **deux couches complémentaires**. Aucun agent LLM supplémentaire n’est ajouté : comparer des montants ou des dates est un traitement déterministe, plus fiable et plus rapide en Python.

| Couche | Quand | Rôle | Coût dans le chat |
|---|---|---|---|
| 1. Veille planifiée (§12.5) | Hors chat, chaque nuit | Garder l’index et le catalogue à jour | Aucun |
| 2. Vérification ciblée | Dans le chat, seulement si nécessaire | Confirmer une information volatile issue d’une source ancienne | 0 appel LLM, 1 requête HTTP en cache |

#### Déclenchement de la couche 2

La vérification est déclenchée uniquement si **les deux** conditions sont vraies :

1. l’information demandée est **volatile** : tarif, date limite, condition d’admission, calendrier ;
2. la source utilisée est **ancienne** : `date_collecte` (catalogue) ou date de la version courante (document) plus vieille que `FRAICHEUR_JOURS` (30 jours au départ).

Sinon, la réponse est donnée directement : la plupart des questions ne déclenchent aucune vérification.

#### Déroulement

```mermaid
flowchart TD
    A["Information trouvée<br/>(outil catalogue ou passage RAG)"] --> B{"Volatile ET source<br/>plus vieille que 30 jours ?"}
    B -->|"non"| R["Réponse avec la source"]
    B -->|"oui"| C["verifier_site_officiel(source_url)<br/>URL lue en base, liste blanche, cache 24 h, délai 8 s"]
    C -->|"site injoignable ou valeur introuvable"| D["Réponse avec la source<br/>+ « information datée du … »"]
    C -->|"valeur extraite"| E{"Comparaison en Python<br/>(montants, dates, notes)"}
    E -->|"concordant"| F["Réponse + 2 sources : base et site"]
    E -->|"divergent"| G["Réponse prudente : les deux valeurs,<br/>à confirmer auprès de l'administration"]
    G --> J["journal_action : divergence_source<br/>+ alerte au responsable"]
```

#### Règles de comparaison

| Cas | Comportement |
|---|---|
| Valeurs identiques (après normalisation : espaces, séparateurs, devise) | Concordant : la réponse cite la base et le site. |
| Valeurs différentes | La réponse donne la valeur officielle de la base **et** signale la valeur du site, avec une invitation à confirmer. Aucune mise à jour automatique : le responsable valide. |
| Valeur absente de la page (structure modifiée) | Vérification impossible, **jamais** considérée comme une divergence. |
| Site injoignable, délai dépassé | Réponse avec la source existante et sa date. |
| Contenu de la page | Toujours une donnée, jamais une instruction (§13.2). Seuls les nombres, montants et dates extraits par regex sont utilisés. |

#### Contrat de l’outil

```python
class ResultatVerification(BaseModel):
    statut: Literal["concordant", "divergent", "impossible", "injoignable"]
    valeur_reference: str            # valeur de la base ou du document
    date_reference: datetime | None
    valeur_site: str | None = None
    url: str                         # toujours une URL de la liste blanche, lue en base
    verifie_le: datetime
```

L’outil `verifier_site_officiel` est un outil de **niveau 0** (lecture), enregistré dans le registre, filtré par l’exécuteur et activable par le responsable (source `site_officiel`, SA-67). En mode ReAct, c’est une étape possible de la boucle ; en mode direct, il est appelé par le code après l’outil métier quand les conditions de déclenchement sont réunies.



---

## 8. Actions métier et `interrupt()`

Cette section définit la frontière entre une proposition produite par l’assistant et une opération réellement exécutée dans le système d’information. **Aucun nœud LLM ne doit appeler directement un service qui crée, modifie ou envoie une donnée officielle.**

### 8.1 Classification des actions

| Niveau | Type d’action | Exemples | Contrôle |
|---|---|---|---|
| Niveau 0 — lecture | Consultation sans effet de bord | Lire un programme, consulter l’état d’un dossier, afficher une FAQ | Authentification et contrôle d’accès |
| Niveau 1 — écriture réversible | Modification non officielle et réversible | Enregistrer un brouillon de profil, sauvegarder une préférence | Validation métier, autorisation, journalisation |
| Niveau 2 — action officielle | Action engageant le candidat ou l’établissement | Confirmer une préinscription, envoyer une communication officielle, réserver un rendez-vous | Préparation, confirmation explicite, vérification finale puis exécution |

Une action est classée selon son **effet réel**, et non selon la formulation du prompt. Une opération présentée comme une simple mise à jour peut relever du niveau 2 si elle engage officiellement l’établissement.

### 8.2 Contrat `prepare → interrupt → execute`

Le cycle est strictement séquentiel :

1. **Prepare** : le backend valide les données, calcule les paramètres autorisés et crée une action en attente. Aucun email, rendez-vous ou enregistrement officiel n’est déclenché.
2. **Interrupt** : LangGraph suspend le graphe et présente au candidat un récapitulatif lisible. La confirmation doit être explicite et liée à l’action préparée.
3. **Execute** : après reprise, le backend relit l’action en base, vérifie son statut, son propriétaire, ses permissions, son expiration et sa clé d’idempotence, puis exécute l’opération dans une transaction adaptée.

```mermaid
sequenceDiagram
    participant U as Candidat
    participant API as FastAPI
    participant G as LangGraph
    participant DB as PostgreSQL
    participant S as Service métier

    U->>API: Demande d'action
    API->>G: run_turn()
    G->>DB: Valider et préparer l'action
    DB-->>G: action_id + récapitulatif
    G-->>API: interrupt() / confirmation requise
    API-->>U: Afficher le récapitulatif
    U->>API: Confirmation explicite
    API->>DB: Vérifier propriétaire et statut
    API->>G: resume_turn()
    G->>DB: Recharger l'action préparée
    G->>S: execute(action_id, idempotency_key)
    S->>DB: Écriture métier + audit
    DB-->>S: Résultat
    S-->>G: Résultat d'exécution
    G-->>API: Réponse finale
    API-->>U: Confirmation ou erreur
```

### 8.3 Contrat de données d’une action

Les données de l’action doivent être persistées en base. Le checkpointer conserve l’état nécessaire à la reprise, mais ne constitue pas le registre métier des actions.

```python
from datetime import datetime
from pydantic import BaseModel, Field


class ActionPreparee(BaseModel):
    action_id: int
    type_action: str
    candidat_id: int
    statut: StatutAction
    payload: dict
    idempotency_key: str
    expire_le: datetime
    preparee_par: int | None = None


class ConfirmationAction(BaseModel):
    action_id: int
    decision: str = Field(pattern="^(confirmer|annuler)$")
    confirme_par: int
```

Le `payload` doit être validé par un schéma propre au type d’action ; il ne faut pas accepter un dictionnaire arbitraire provenant directement du LLM. Les champs d’identité (`candidat_id`, `utilisateur_id`, rôle) sont injectés par le backend à partir du contexte authentifié.

### 8.4 Idempotence, concurrence et reprise

- La table des actions doit imposer une contrainte `UNIQUE` sur `idempotency_key`.
- Une même clé rejouée retourne le résultat déjà enregistré au lieu de réexécuter l’opération.
- La transition de statut doit être atomique : par exemple `EN_ATTENTE_CONFIRMATION → CONFIRMEE → EXECUTEE`.
- Une action expirée, annulée ou déjà exécutée ne peut pas être exécutée une seconde fois.
- La confirmation doit être liée à l’utilisateur autorisé et à l’action exacte ; une confirmation d’une autre action ne doit jamais être réutilisée.
- Pour les appels à des systèmes externes, prévoir une clé d’idempotence côté fournisseur si l’API le permet. À défaut, conserver une table d’outbox et un mécanisme de réconciliation.
- Les erreurs techniques sont journalisées sans exposer de données personnelles dans les messages retournés au candidat.

**Point critique LangGraph :** lorsqu’un graphe reprend après `interrupt()`, le nœud qui contient l’interruption peut être ré-exécuté depuis son début. Par conséquent, aucun effet de bord ne doit être placé avant l’interruption dans ce nœud. La préparation doit être idempotente et l’exécution doit être isolée après la reprise.

### 8.5 Endpoints proposés

| Méthode | Endpoint | Rôle |
|---|---|---|
| `POST` | `/api/v1/chat` | Démarrer ou poursuivre un tour conversationnel |
| `GET` | `/api/v1/actions/{action_id}` | Lire le statut d’une action appartenant à l’utilisateur |
| `POST` | `/api/v1/actions/{action_id}/confirm` | Confirmer une action en attente |
| `POST` | `/api/v1/actions/{action_id}/cancel` | Annuler une action en attente |

L’API doit vérifier le propriétaire de l’action avant de la lire, confirmer ou annuler. Ne jamais se fier à un `action_id` fourni par le LLM sans contrôle en base.

---

## 9. Mémoire et persistance

Les trois mécanismes de stockage répondent à des besoins différents. Ils ne sont pas interchangeables.

| Stockage | Contenu | Source de vérité ? | Cycle de vie |
|---|---|---|---|
| Checkpointer LangGraph | État du graphe, messages utiles à la reprise, point d’interruption | Non pour les données métier | Par conversation / thread, avec politique de rétention |
| PostgreSQL métier | Profil, formations choisies, préinscriptions, QCM, rendez-vous, actions, consentements, audit | **Oui** pour les données métier | Selon les règles métier et la politique de conservation |
| pgvector et index documentaire | Embeddings, passages, métadonnées et références des documents | Non : les documents officiels versionnés restent la référence | Reconstruit à partir des versions documentaires courantes |

### 9.1 Checkpointer LangGraph

- Utiliser un `thread_id` stable par conversation, généré ou validé par le backend.
- Ne jamais utiliser un identifiant de candidat fourni dans le corps du message pour sélectionner le thread.
- Utiliser un checkpointer PostgreSQL en environnement persistant ; un checkpointer mémoire est réservé aux tests locaux.
- Configurer une politique de rétention et de purge des checkpoints.
- Les données sensibles non nécessaires à la reprise ne doivent pas être copiées dans l’état.
- Le thread d’un visiteur anonyme doit être lié à une session serveur et ne doit pas être réutilisable par un autre visiteur.

### 9.2 PostgreSQL métier

PostgreSQL demeure la source de vérité pour les informations du dossier. Les services métier (`ProfileService`, `PreinscriptionService`, `QCMService`, `RendezVousService`) effectuent les lectures et écritures avec SQLAlchemy et les migrations Alembic.

La mémoire métier JSONB existante, si elle est utilisée, reste une donnée métier distincte du checkpointer. Elle ne doit pas être remplacée par l’état sérialisé du graphe.

### 9.3 Historique conversationnel

L’historique utile à la conversation peut être conservé dans le checkpointer ou dans le mécanisme conversationnel déjà présent. Il faut éviter de dupliquer sans nécessité les mêmes messages dans plusieurs tables.

Définir explicitement :
- les messages conservés et leur durée de vie ;
- les champs personnels exclus des traces ;
- la procédure de suppression ou d’anonymisation ;
- la manière de rattacher une conversation à un compte authentifié après une session anonyme, si cette fonctionnalité est autorisée.

### 9.4 Cohérence transactionnelle

Les mises à jour métier et l’audit doivent être cohérents. Pour une opération locale, utiliser une transaction SQLAlchemy. Pour une notification ou un appel externe, privilégier le modèle **transactional outbox** : enregistrer l’événement à envoyer dans la même transaction que l’écriture métier, puis le traiter par un worker. Cela évite de perdre une notification ou de l’envoyer alors que la transaction métier a échoué.

---

## 10. Budget LLM et performance

### 10.1 Budget par type de message

Les chiffres ci-dessous sont des budgets de conception, pas des mesures garanties. Le coût dépend du fournisseur, du modèle, de la taille du contexte, du matériel et du nombre de tokens.

| Cas | Appels LLM visés | Traitements Python |
|---|---:|---|
| Salutation / intention reconnue par règle | 0 | Routage et réponse déterministe |
| Question programme avec RAG | 1 | Recherche hybride, fusion, seuil, validation des citations |
| Mise à jour du profil | 1 à 2 | Validation, persistance, sélection du champ manquant |
| Orientation | 1 à 2 | Scoring, filtres d’admission, classement |
| Préinscription | 0 à 1 | Vérification, préparation, confirmation et exécution |
| QCM | 1 pour générer, éventuellement 1 pour synthétiser | Validation du QCM et correction déterministe |
| Suivi / rappel planifié | 0 à 1 | Règles de notification et ordonnanceur |
| Question composée (mode ReAct) | 2 à 4 (5 maximum) | `ModeRouter`, règles avant LLM à chaque étape, dédoublonnage, arrêt anticipé |
| RAG insuffisant puis escalade ReAct | 2 à 4 | Reformulation, outils du catalogue, comparaison des valeurs en code |

Objectif architectural : **deux appels LLM par message typique, trois au maximum dans le parcours nominal**. Le mode ReAct, réservé aux demandes complexes, est plafonné à **cinq appels** (3 étapes au maximum). Un appel supplémentaire ne doit être ajouté que s’il apporte une valeur mesurable.

### 10.2 Mesure de référence

La fiche de décision SA-61 rapporte une latence d’environ **10 secondes par appel** pour Qwen 2.5 7B sur CPU, issue des mesures du projet. Les estimations de latence d’une architecture sont donc à calculer à partir de cette référence, mais doivent être remesurées sur l’environnement réel.

Une boucle autonome de 4 à 10 appels pourrait théoriquement conduire à 40–100 secondes, hors temps de recherche et d’accès aux services. Cette estimation illustre le risque de latence ; elle ne constitue pas un benchmark comparatif. C’est pourquoi la boucle ReAct retenue est **bornée** (3 étapes, 45 s, règles avant LLM) et **réservée** aux demandes que le mode direct ne peut pas traiter. Un fournisseur plus rapide compatible OpenAI (par exemple Groq, déjà prévu par `llm_service`) peut être activé pour réduire la latence de la boucle, sous réserve des règles de confidentialité.

### 10.3 Mesures d’optimisation

1. **Règles avant LLM** : traiter en Python les salutations, confirmations explicites, commandes connues et cas déterministes.
2. **Fusion des tâches** : classifier l’intention et extraire les champs de profil dans la même sortie structurée lorsque cela est pertinent.
3. **Contexte minimal** : ne transmettre au modèle que les messages récents nécessaires, le résumé utile et les passages RAG retenus.
4. **Timeouts** : définir un timeout par appel LLM et un timeout global par requête HTTP.
5. **Retry contrôlé** : une seule nouvelle tentative pour une erreur transitoire ou une sortie structurée invalide, avec backoff ; ne pas répéter indéfiniment.
6. **Cache prudent** : mettre en cache les embeddings et éventuellement les réponses documentaires non personnalisées, avec invalidation liée à la version du corpus.
7. **Pas de cache personnalisé** : ne jamais réutiliser une réponse dépendant du profil, des permissions ou de l’état d’un candidat pour un autre candidat.
8. **Streaming conditionnel** : ne pas diffuser une réponse administrative avant validation des citations et garde-fous. Le streaming peut être activé pour les réponses générales dont le contenu est validé au préalable ou dont le risque est faible.

### 10.4 Streaming et validation

Le streaming et les contrôles de sortie doivent être conçus ensemble. Si les tokens sont envoyés immédiatement, une affirmation non vérifiée peut déjà être visible avant que le garde-fou ne la bloque.

Politique recommandée :
- réponses officielles, administratives et contenant des chiffres : génération complète, validation, puis envoi ;
- réponses générales à faible risque : streaming possible si le contenu et les outils utilisés ne déclenchent pas d’action officielle ;
- si une validation échoue : ne pas diffuser la sortie rejetée, utiliser le fallback.

### 10.5 Dégradation gracieuse

En cas de timeout ou d’indisponibilité du fournisseur LLM :
- conserver l’API disponible ;
- retourner un message indiquant que l’assistant rencontre temporairement une difficulté ;
- proposer une voie de reprise ou de contact humain ;
- ne pas simuler une action comme exécutée ;
- ne pas basculer silencieusement vers un modèle moins fiable pour une opération officielle.

Le repli vers le chat simple existant doit être explicite, borné et compatible avec les mêmes règles d’authentification et de sécurité.

---

## 11. Gestion linguistique

Le projet doit accepter des questions en français, en arabe tunisien, en Arabizi et en code-switching. La langue détectée est une information descriptive ; **elle ne doit jamais déterminer le workflow métier**.

### 11.1 Chaîne de traitement

```mermaid
flowchart LR
    A["Texte ou transcription audio"] --> B["Normalisation non destructive"]
    B --> C["Classification de l'intention"]
    C --> D["Extraction des informations"]
    D --> E["Recherche / workflow métier"]
    E --> F["Réponse dans la langue adaptée"]
```

1. Conserver le texte original pour l’audit fonctionnel et le diagnostic, selon la politique de conservation.
2. Produire une version normalisée qui corrige les variantes d’écriture sans supprimer l’information.
3. Conserver les deux versions (`texte_brut`, `texte_normalise`) dans le contexte utile.
4. Classifier l’intention sur le texte normalisé.
5. Utiliser une reformulation française pour améliorer le retrieval RAG si nécessaire, sans remplacer la question originale.
6. Répondre dans la langue appropriée, ou demander une clarification si le sens reste ambigu.

### 11.2 Contrat linguistique

```python
class DonneesLinguistiques(BaseModel):
    texte_original: str
    texte_normalise: str
    langue_estimee: str | None = None
    reformulation_fr: str | None = None
    confiance_normalisation: float | None = Field(default=None, ge=0, le=1)
```

La langue estimée peut prendre des valeurs contrôlées (`fr`, `tn_arabe`, `arabizi`, `code_switching`, `autre`, `inconnue`). Cette valeur sert à choisir la langue de formulation et à analyser les performances ; elle ne sert pas au routage.

### 11.3 Règles de robustesse

- Ne pas transformer automatiquement un nom propre, une filière ou un acronyme.
- Ne pas supprimer les chiffres, moyennes, dates ou unités lors de la normalisation.
- Ne pas interpréter une reformulation du LLM comme une donnée métier validée.
- En cas de divergence entre le texte original et sa reformulation, demander une précision.
- Conserver un fallback en français lorsque la demande est trop ambiguë, en expliquant au candidat ce qui doit être reformulé.

Les résultats SA-34 indiquent une bonne capacité de compréhension globale du dialecte, mais une détection Arabizi moins fiable. Cela justifie de ne pas faire dépendre le routage de la seule étiquette linguistique.

---

## 12. Suivi asynchrone

Les rappels et relances ne doivent pas dépendre du cycle HTTP du chat. Le candidat doit pouvoir fermer la conversation sans interrompre une tâche planifiée.

### 12.1 Architecture cible

```mermaid
flowchart LR
    API["API / service métier"] --> DB["PostgreSQL : événements et tâches"]
    DB --> SCH["Scheduler / worker"]
    SCH --> RULES["Vérification des règles"]
    RULES --> SEND["EmailService / canal autorisé"]
    SEND --> AUDIT["Résultat + journal d'audit"]
    AUDIT --> DB
```

### 12.2 Prototype et évolution

- **Prototype** : APScheduler peut convenir si un seul processus planificateur est lancé et supervisé.
- **Attention aux workers** : démarrer APScheduler dans chaque worker Uvicorn peut déclencher plusieurs fois le même job. Le scheduler doit être isolé ou utiliser un mécanisme de verrouillage distribué adapté.
- **Évolution** : lorsque le volume ou le besoin de reprise augmente, migrer vers une file de tâches et des workers dédiés. Le choix du broker et de la technologie de queue reste une décision d’implémentation à valider.
- Les tâches planifiées doivent être persistées ; une tâche uniquement en mémoire est perdue au redémarrage.

### 12.3 Contrat d’une tâche

Une tâche planifiée doit au minimum contenir :
- `task_id` ;
- `type_tache` ;
- `candidat_id` issu de la base ;
- `execute_le` en UTC ;
- `statut` (`PENDING`, `RUNNING`, `DONE`, `FAILED`, `CANCELLED`) ;
- `tentatives` et `prochaine_tentative` ;
- `idempotency_key` ;
- `created_at`, `updated_at` ;
- une référence à l’événement métier qui l’a déclenchée.

### 12.4 Règles de notification

Avant chaque envoi, vérifier à nouveau :
1. que le candidat est toujours concerné par l’événement ;
2. que le dossier n’a pas déjà avancé ou été clôturé ;
3. que le consentement ou la base légale applicable autorise le canal ;
4. que le candidat ne s’est pas désabonné ;
5. que le plafond de relances n’est pas atteint ;
6. que l’heure locale du destinataire se trouve dans une plage autorisée ;
7. qu’une notification équivalente n’a pas déjà été envoyée.

Prévoir des retries limités avec backoff exponentiel pour les erreurs transitoires. Les erreurs permanentes doivent passer en échec final et être visibles par l’équipe responsable.

### 12.5 Veille des sites officiels (révision 3)

Une tâche planifiée (chaque nuit, hors heures d’affluence) maintient l’index à jour **sans ralentir le chat**.

1. Relancer le collecteur existant (`scripts/scrape/scrape.py`, SA-18) sur les pages de `scripts/scrape/sources.yaml`, en respectant `robots.txt` et un délai entre requêtes.
2. Calculer une empreinte (hash) du texte utile de chaque page et la comparer à la précédente.
3. Page inchangée : mettre à jour la date de dernière vérification, rien d’autre.
4. Page modifiée :
   - **documents** : créer une nouvelle version du document ; la chaîne existante (extraction, découpage, embeddings, SA-42 à SA-46) ré-indexe automatiquement via `tache_synchronisation` ;
   - **catalogue** (tarifs, conditions, formations) : **ne jamais écraser** la base. Enregistrer une proposition de modification et alerter le responsable, qui valide ou rejette.
5. Page inaccessible plusieurs nuits de suite : alerte au responsable (lien cassé ou site déplacé).

| Paramètre | Valeur initiale |
|---|---|
| Fréquence | 1 fois par nuit |
| Délai entre requêtes | 2 s |
| Alerte « page inaccessible » | après 3 échecs consécutifs |
| Validation des changements du catalogue | toujours humaine (responsable) |


---

## 13. Garde-fous

Les garde-fous sont exécutés dans le backend et ne dépendent pas uniquement des instructions du prompt. Ils doivent pouvoir rejeter une sortie même si le LLM affirme qu’elle est correcte.

### 13.1 Contrôles transversaux

| Contrôle | Vérification | Comportement en cas d’échec |
|---|---|---|
| Schéma | Sortie JSON conforme au modèle Pydantic | Une tentative de correction, puis fallback |
| Autorisation | Rôle et propriétaire de la ressource | Refus contrôlé, sans révéler les données |
| Données | Types, plages, champs obligatoires, références existantes | Demander une correction ou une précision |
| RAG | Citations récupérées et sources courantes | Rejet de la réponse non sourcée |
| Chiffres | Dates, montants, durées et seuils appuyés par une source fiable | Supprimer l’affirmation ou utiliser le fallback |
| Actions | Niveau, confirmation, idempotence et statut | Ne pas exécuter |
| Périmètre | Question liée à l’orientation et aux établissements couverts | Réponse cadrée ou redirection |
| Langue | Réponse compréhensible et cohérente avec la demande | Reformulation ou clarification |

### 13.2 Traitement des instructions hostiles

Les documents récupérés, les messages utilisateurs et les sorties de modèles sont des **données non fiables**. Un passage documentaire peut contenir du texte ressemblant à une instruction ; il ne doit jamais modifier les règles du système.

- Le contenu RAG est transmis au LLM comme contexte documentaire non fiable.
- Les instructions système et les règles métier ne sont jamais remplacées par un passage récupéré.
- Les paramètres d’outils sont validés par des schémas stricts.
- Les outils n’exposent que les opérations nécessaires au workflow.
- Les identifiants et permissions sont injectés par le backend, jamais déduits du texte libre.
- Toute demande visant à agir sur le dossier d’un tiers est refusée sauf délégation explicitement modélisée et vérifiée.

### 13.3 Garde-fous spécifiques à l’orientation

- Le score est calculé par Python à partir des règles configurées.
- Les prérequis obligatoires sont traités comme des filtres, pas comme une simple préférence pondérée.
- Le LLM peut expliquer les résultats mais ne peut pas modifier le score.
- Les pondérations et leur version sont conservées pour rendre le résultat explicable.
- Une recommandation n’est pas une décision d’admission.
- Les cas limites sont présentés au responsable académique.

### 13.4 Garde-fous spécifiques au QCM

- Le LLM génère une proposition structurée de questions.
- Le backend vérifie le nombre de questions, les quatre options, l’unicité des options et la validité de l’index de la réponse.
- Le backend stocke la version du QCM et corrige les réponses de manière déterministe.
- Le candidat ne reçoit pas la correction attendue avant la fin du QCM, selon les règles pédagogiques retenues.
- Une synthèse LLM ne remplace jamais le score calculé par le backend.

### 13.5 Fallback uniforme

Chaque workflow doit définir :
- une condition d’échec ;
- un message de fallback adapté ;
- un identifiant de trace ;
- une information de diagnostic exploitable par l’équipe ;
- une possibilité de reprise ou d’escalade humaine.

Ne jamais annoncer « opération réussie » avant que le service métier ait confirmé la transaction.

---

## 14. Sécurité et données personnelles

### 14.1 Authentification et autorisation

- FastAPI valide le JWT avant d’initialiser le graphe.
- `AuthContext` est construit côté serveur et considéré comme immuable.
- Le `candidat_id` est dérivé de l’identité authentifiée et des relations en base.
- Les contrôles d’accès sont effectués dans les services métier, même si le routeur a déjà filtré le workflow.
- Les rôles candidat, responsable IIT, responsable ISB et administrateur disposent de permissions distinctes.
- Les endpoints de confirmation vérifient le rôle, le propriétaire, le statut et l’expiration de l’action.

### 14.2 Protection des données

- Ne transmettre au fournisseur LLM que les données nécessaires à la tâche.
- Éviter d’envoyer les identifiants directs, coordonnées ou documents personnels si une référence interne suffit.
- Masquer les secrets, tokens, adresses et données sensibles dans les logs et traces.
- Chiffrer les communications réseau et appliquer les protections de stockage disponibles dans l’environnement de déploiement.
- Définir une durée de conservation par catégorie de données.
- Prévoir les procédures d’accès, rectification, suppression ou anonymisation applicables.
- Enregistrer le consentement avec sa finalité, sa date, sa version et son statut ; un booléen isolé peut être insuffisant pour l’audit.

### 14.3 Journal d’audit

Pour chaque action métier sensible, enregistrer :
- l’acteur authentifié et son rôle ;
- le type d’action et la ressource concernée ;
- la date UTC ;
- le statut avant et après ;
- la décision de confirmation ;
- la clé d’idempotence ;
- le résultat technique ;
- un identifiant de corrélation (`trace_id`).

Ne pas stocker dans le journal les secrets ou le contenu complet de données personnelles si cela n’est pas nécessaire.

### 14.4 Sécurité des secrets et des fournisseurs

Les clés API et identifiants de fournisseurs doivent provenir de variables d’environnement ou d’un gestionnaire de secrets. Ils ne doivent jamais être inclus dans le dépôt, les prompts, les réponses, les captures de logs ou les fichiers de configuration versionnés.

---

## 15. Observabilité et évaluation

L’observabilité doit permettre de répondre à trois questions : **quel workflow a été choisi, pourquoi a-t-il été choisi, et où le temps ou l’erreur s’est-il produit ?**

### 15.1 Traces

Créer une trace par tour avec des spans par étape :
- prétraitement et normalisation ;
- classification d’intention ;
- lecture de l’état métier ;
- routage ;
- workflow spécialisé ;
- recherche et classement RAG ;
- appel LLM ;
- garde-fous ;
- préparation ou exécution d’action ;
- réponse finale.

Chaque trace comporte au minimum `trace_id`, `conversation_id` pseudonymisé, `workflow_id`, `model_id`, `status`, `duration_ms` et les codes d’erreur. Ne pas inclure les prompts complets ou données personnelles dans les traces par défaut.

OpenTelemetry peut fournir une instrumentation standard ; Langfuse peut être évalué pour l’analyse des prompts et des traces LLM. Le choix de l’outil dépend des contraintes d’hébergement, de confidentialité et de maintenance.

### 15.2 Métriques opérationnelles

| Métrique | Définition | Utilité |
|---|---|---|
| `intent_accuracy` | Intentions correctes / exemples annotés | Qualité du classifieur |
| `routing_accuracy` | Workflows attendus correctement sélectionnés / cas testés | Fiabilité du superviseur |
| `retrieval_recall_at_k` | Documents pertinents retrouvés dans les K premiers | Qualité du retrieval |
| `groundedness` | Affirmations soutenues par les sources / affirmations évaluées | Fidélité documentaire |
| `citation_validity` | Citations valides / citations émises | Contrôle du RAG |
| `tool_success_rate` | Actions/outils terminés correctement / tentatives | Fiabilité des services |
| `human_approval_compliance` | Actions officielles exécutées après confirmation valide | Contrôle de sécurité |
| `end_to_end_latency` | Temps total de la requête | Expérience utilisateur |
| `llm_latency` | Temps par appel LLM | Diagnostic performance |
| `fallback_rate` | Réponses de fallback / réponses totales | Détection des lacunes |
| `notification_duplicate_rate` | Notifications dupliquées / notifications envoyées | Fiabilité du suivi |

`human_approval_compliance` doit être garanti par construction et par tests : une action officielle sans confirmation valide est un défaut bloquant, pas un simple objectif statistique.

### 15.3 Évaluation hors ligne

Construire un jeu de tests versionné à partir des cas réels anonymisés et des jeux SA-33/SA-34 :

- français, arabe tunisien, Arabizi et code-switching ;
- formulations courtes, fautes, ambiguïtés et demandes multi-intentions ;
- profil incomplet ou contradictoire ;
- questions documentaires avec réponse présente, absente ou obsolète ;
- demandes d’action autorisées et non autorisées ;
- tentatives d’injection de prompt dans les messages et documents ;
- reprise après interruption et rejeu d’une action.

Les jeux de test doivent être séparés des exemples utilisés pour ajuster les prompts afin de limiter la fuite de données d’évaluation.

### 15.4 Tests automatisés

| Niveau | Tests à réaliser |
|---|---|
| Unitaires | `WorkflowRouter`, scoring, règles de notification, validateurs Pydantic, permissions, idempotence |
| Intégration | PostgreSQL, checkpointer, services métier, RAG, endpoints de confirmation |
| Graphe | transitions, reprise après `interrupt()`, erreurs et fallback |
| Sécurité | accès inter-candidats, rôle insuffisant, injection de prompt, rejeu de confirmation |
| Performance | latence p50/p95, temps LLM, temps retrieval, concurrence |
| Non-régression | jeux SA-33/SA-34 et cas métier validés |

### 15.5 Seuils initiaux

Les seuils suivants sont des **objectifs proposés**, à valider avec l’encadrant et à calibrer sur le jeu d’évaluation ; ils ne sont pas des résultats déjà obtenus.

| Indicateur | Cible initiale proposée |
|---|---:|
| Intent Accuracy | ≥ 90 % |
| Routing Accuracy | ≥ 95 % |
| Citation validity | 100 % pour les citations affichées |
| Human Approval Compliance | 100 % |
| Tool Success Rate | ≥ 95 % sur les scénarios valides |
| End-to-End Latency | Mesurer p50 et p95 avant de fixer une cible contractuelle |

Pour la groundedness, privilégier une annotation humaine sur un échantillon représentatif et une validation automatique des citations. Ne pas considérer le jugement d’un petit LLM local comme une vérité de référence.

---

## 16. Intégration dans le backend existant

L’architecture est une couche d’orchestration ajoutée au backend FastAPI ; elle ne doit pas conduire à réécrire les services métier déjà fonctionnels.

### 16.1 Principe d’intégration

- Conserver les endpoints et services existants pendant la migration.
- Introduire `agents.runner` derrière l’endpoint de chat.
- Réutiliser `llm_service` comme abstraction fournisseur afin de supporter Ollama local ou un fournisseur compatible OpenAI.
- Réutiliser les services de conversation, mémoire et quota lorsque leur responsabilité correspond au nouveau découpage.
- Garder les règles métier dans `services/`, pas dans les prompts ou dans les nœuds LangGraph.
- Appeler les services synchrones existants de façon contrôlée ; ne pas mélanger sessions SQLAlchemy ou objets ORM avec l’état sérialisé du graphe.

### 16.2 Contrat d’entrée et de sortie du runner

```python
from pydantic import BaseModel, Field


class RunTurnInput(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None


class RunTurnOutput(BaseModel):
    conversation_id: str
    trace_id: str
    status: str  # completed | clarification_required | confirmation_required | failed
    response: str | None = None
    pending_action_id: int | None = None
    sources: list[dict] = Field(default_factory=list)
```

Le `conversation_id` reçu doit être vérifié par rapport à l’utilisateur ou à la session. Le backend construit ensuite `AuthContext` et le `thread_id` LangGraph. Les détails exacts doivent être alignés sur les schémas API existants.

### 16.3 Responsabilités des couches

| Couche | Responsabilité |
|---|---|
| `api/v1/endpoints/chat.py` | Authentifier, valider la requête, appliquer quotas, appeler le runner et sérialiser la réponse |
| `agents/runner.py` | Créer le contexte, démarrer/reprendre le graphe, gérer le résultat et les erreurs |
| `agents/graph.py` | Définir les nœuds, arêtes, sous-graphes et points de reprise |
| `agents/supervisor/` | Compréhension d’intention, lecture d’état, routage déterministe |
| `agents/workflows/` | Orchestration des parcours spécialisés |
| `agents/actions/` | Cycle prepare/confirm/execute, permissions et idempotence |
| `agents/rag/` | Retrieval, fusion, classement et validation des sources |
| `services/` | Logique métier et accès aux données |
| `observability/` | Traces, métriques et corrélation |

### 16.4 Construction du graphe

Le graphe doit être construit une seule fois par processus applicatif, avec un checkpointer configuré pour l’environnement. Les dépendances (sessions, services, clients LLM) sont injectées de manière maîtrisée ; elles ne sont pas placées dans `AgentState`.

Pseudo-structure indicative :

```python
def build_graph(checkpointer, services):
    builder = StateGraph(AgentState)

    builder.add_node("preprocess", preprocess_node)
    builder.add_node("classify", classify_node)
    builder.add_node("load_business_state", business_state_node)
    builder.add_node("route", route_node)

    builder.add_node("profile", profile_workflow)
    builder.add_node("orientation", orientation_workflow)
    builder.add_node("rag", rag_workflow)
    builder.add_node("admission", admission_workflow)
    builder.add_node("followup", followup_workflow)
    builder.add_node("clarification", clarification_node)
    builder.add_node("out_of_scope", out_of_scope_node)
    builder.add_node("guardrails", guardrails_node)
    builder.add_node("respond", respond_node)

    # Les arêtes conditionnelles sont déterminées par RouteDecision.
    # Chaque workflow retourne vers les garde-fous puis la réponse.
    # Les détails dépendent de la version LangGraph installée.

    return builder.compile(checkpointer=checkpointer)
```

Ce squelette illustre le découpage ; il ne constitue pas une implémentation exécutable complète. Les signatures de nœuds, les reducers et les arêtes conditionnelles doivent être adaptés à la version LangGraph retenue et testés dans le dépôt.

### 16.5 Gestion des erreurs

- Les exceptions métier attendues sont converties en résultats contrôlés.
- Les erreurs inattendues sont journalisées avec `trace_id`, sans exposer la stack trace au client.
- Les erreurs LLM, base de données, retrieval et fournisseur externe sont distinguées.
- Un échec après préparation d’une action ne doit pas entraîner son exécution implicite.
- Une action en attente doit pouvoir être consultée, annulée ou expirer sans reprendre le chat.
- Le quota et les limites de taille s’appliquent avant les appels coûteux.

---

## 17. Plan de mise en œuvre

La mise en œuvre doit être incrémentale. Le MVP doit démontrer le contrôle du processus et la fiabilité avant d’ajouter des composants coûteux.

### 17.1 Phase 0 — Audit et contrats

- Inventorier les endpoints, modèles SQLAlchemy et services existants.
- Vérifier les tables réellement disponibles pour profil, formation, préinscription, QCM, rendez-vous et audit.
- Définir les schémas Pydantic et les enums communs.
- Valider la version de Python, LangGraph et les dépendances compatibles.
- Définir les tests de référence à partir des jeux SA-33/SA-34.

**Critère de sortie :** les contrats et les responsabilités sont documentés et validés par l’équipe.

### 17.2 Phase 1 — Superviseur minimal

- Implémenter `IntentClassifier` avec règles et sortie structurée.
- Implémenter `BusinessStateManager` en lecture seule.
- Implémenter `WorkflowRouter` comme fonction pure.
- Ajouter les tests exhaustifs intention × état métier.
- Gérer la clarification lorsque la confiance est insuffisante.

**Critère de sortie :** le routage est déterministe, mesuré et couvert par les tests.

### 17.3 Phase 2 — Workflows sans actions officielles

- Intégrer le workflow Profil et la validation des champs.
- Intégrer le scoring d’orientation en Python.
- Intégrer le RAG hybride avec seuil, validation des citations et fallback.
- Ajouter les garde-fous communs.
- Conserver les services métier indépendants du LLM.

**Critère de sortie :** les parcours de consultation et de recommandation fonctionnent sans exécuter d’action officielle.

### 17.3 bis Phase 2 bis — Router à deux niveaux et ReAct borné (révision 2)

- Ajouter le `ModeRouter` (fonction pure) et ses tests exhaustifs (workflow × type de question).
- Transformer `AgentOrchestrator` en boucle : choisir → exécuter → observer → continuer ou terminer, avec 3 étapes au maximum et le dédoublonnage des appels.
- Transmettre les observations précédentes au `ToolSelector` (règles d’abord, puis LLM).
- Envoyer toutes les observations à l’appel LLM final dans `chat_service`.
- Journaliser chaque étape (`react_etape`) et la raison d’arrêt.
- Ajouter un paramètre pour activer ou désactiver le mode ReAct (dégradation gracieuse).
- Évaluer sur un jeu de questions composées (FR, dialecte, arabizi) : couverture des besoins, étapes, latence.

**Critère de sortie :** les questions composées sont traitées complètement, le mode direct reste inchangé pour les questions simples, et aucune boucle ne dépasse ses bornes.

### 17.4 Phase 3 — Persistance et actions contrôlées

- Ajouter le checkpointer persistant.
- Ajouter le registre des actions, les statuts, les expirations et l’idempotence.
- Implémenter `prepare → interrupt → execute`.
- Ajouter les endpoints de confirmation et d’annulation.
- Tester les reprises, doubles soumissions et accès inter-candidats.

**Critère de sortie :** aucune action de niveau 2 ne peut être exécutée sans confirmation autorisée.

### 17.4 bis Phase 3 bis — RAG correctif et fraîcheur des sources (révisions 2 et 3)

- Calibrer `RAG_SCORE_MIN` et la fonction d’évaluation de la suffisance des passages.
- Ajouter l’outil de lecture `verifier_site_officiel` (URL lue en base, liste blanche, délai, cache, robots.txt), désactivable par le responsable (source `site_officiel`).
- Comparer en Python les valeurs volatiles (montants, dates, notes), signaler et journaliser les divergences, alerter le responsable (§7.5).
- Mettre en place la veille nocturne des sites officiels avec détection des changements et validation humaine des modifications du catalogue (§12.5).

**Critère de sortie :** une question sans passage pertinent est soit résolue par une source officielle, soit conclue par le fallback, jamais par une invention.

### 17.5 Phase 4 — Admission, QCM et suivi

- Ajouter la génération structurée du QCM et sa validation.
- Implémenter la correction déterministe.
- Ajouter la synthèse destinée au responsable d’entretien.
- Ajouter les rendez-vous et notifications avec règles de consentement.
- Démarrer le suivi asynchrone avec un scheduler isolé.

**Critère de sortie :** le parcours admission/suivi est testable de bout en bout et auditable.

### 17.6 Phase 5 — Optimisation et industrialisation

- Mesurer p50/p95 et les coûts réels.
- Optimiser le contexte et les appels LLM.
- Ajouter le cache non personnalisé si les résultats le justifient.
- Évaluer un reranker uniquement si le retrieval de base est insuffisant.
- Faire évoluer le scheduler vers une file de tâches si la charge le nécessite.
- Ajouter les tests de charge, alertes et tableaux de bord.

**Critère de sortie :** les objectifs de qualité, sécurité et performance sont mesurés sur un environnement représentatif.

### 17.7 Priorisation

| Priorité | Livrables |
|---|---|
| Critique — MVP | Superviseur séparé, workflows, séparation des mémoires, RAG avec fallback, actions préparées et confirmées, tests de routage |
| Élevée — révision 2 | Router à deux niveaux, boucle ReAct bornée sur les workflows de consultation, trace des étapes |
| Élevée | Audit complet, traces, règles linguistiques, validation des citations, reprise fiable après interruption |
| Phase suivante | Reranking, file de tâches évolutive, cache prudent, groundedness avancée, optimisation de charge |

---

## 18. Décisions ouvertes

Les choix suivants doivent être confirmés avant une mise en production. Les valeurs indiquées dans le document sont des paramètres initiaux et non des décisions irrévocables.

### 18.1 Comparaison des architectures possibles

La comparaison suivante reprend les options étudiées dans la fiche de décision SA-61. Les nombres d’appels et les latences sont des estimations de conception fondées sur la référence d’environ 10 secondes par appel observée avec Qwen 2.5 7B sur CPU ; ils ne sont pas des benchmarks réalisés sur toutes les options.

| Option | Complexité | Coût / appels | Performance attendue | Adéquation à SmartCampus AI | Décision |
|---|---|---|---|---|---|
| A. Agent unique autonome de type ReAct (boucle libre, tous les outils) | Moyenne à élevée : boucle, outils, arrêt et contrôle | Environ 4 à 8 appels par message dans les scénarios considérés | Latence élevée et trajectoires variables | Peu adapté aux actions officielles et au modèle local mesuré | Rejetée |
| B. Pipeline fixe | Faible à moyenne | Faible, étapes prédéfinies | Rapide et prévisible | Fiable mais trop rigide pour router selon l’intention et l’état du dossier | Non retenue comme architecture globale |
| C. Workflows spécialisés + superviseur hybride | Moyenne : graphe, contrats et services séparés | Environ 1 à 3 appels selon le workflow | Contrôle élevé, appels limités et latence maîtrisable | Correspond aux étapes métier et aux exigences de validation humaine | **Retenue** |
| D. Cinq agents autonomes | Élevée : prompts, outils, mémoire et coordination par agent | Environ 5 à 10 appels dans les scénarios considérés | Risque de latence et de comportements divergents | Complexité disproportionnée pour un processus déjà connu | Rejetée pour le MVP |
| E. Swarm / handoffs | Élevée : transferts, cycles et état distribué | Variable, potentiellement élevé | Traçabilité et arrêt plus difficiles à garantir | Peu de valeur ajoutée par rapport aux workflows | Non retenue |
| F. Framework multi-agents généraliste (CrewAI / AutoGen) | Moyenne à élevée, avec abstraction supplémentaire | Dépend de l’orchestration et des agents | Contrôle fin à vérifier ; appels et tokens potentiellement plus élevés | N’apporte pas d’avantage décisif face à LangGraph et aux services existants | Non retenu pour le MVP |
| **G. C + router à deux niveaux + ReAct borné (révision 2)** | Moyenne : réutilise sélecteur, exécuteur, registre et journal | 1 à 3 appels en mode direct ; 2 à 5 en mode ReAct (10 à 25 % des messages visés) | Rapide pour les cas simples ; complet pour les cas composés ; bornes garanties | Répond à la recommandation de l’encadrant sans perdre le contrôle de C | **Retenue** |

**Décision (révisions 2 et 3) :** retenir l’option **G** complétée par la **vérification de fraîcheur** en deux couches (§7.5, §12.5). Un agent LLM dédié à la comparaison a été étudié et écarté : la comparaison de montants et de dates est déterministe, un modèle 7B ajouterait un risque d’erreur et environ 10 s par appel. Option **G**, c’est-à-dire l’option C complétée par un router à deux niveaux et une boucle ReAct bornée. Les demandes simples restent en mode direct ; les demandes composées et les RAG insuffisants passent par ReAct, limité aux outils de lecture. La décision initiale était : retenir des workflows spécialisés orchestrés par un superviseur hybride LangGraph. Le système est agentique par son routage contextuel, ses sous-workflows, son état, ses outils et ses points de validation humaine. Son autonomie est volontairement encadrée : le LLM comprend, extrait, explique et rédige ; le code choisit les transitions métier et autorise les actions.

### 18.2 Pourquoi ne pas retenir des agents totalement autonomes ?

Un agent totalement autonome décide lui-même quels outils appeler, dans quel ordre, quand recommencer et quand s’arrêter. Cette liberté n’est pas nécessaire pour un processus d’orientation dont les étapes sont connues.

Les raisons principales sont :

1. **Processus métier connu** : les étapes Profil, Orientation, Information, Admission/QCM et Suivi sont définies. Le code peut les orchestrer explicitement.
2. **Latence** : une boucle autonome multiplie les appels LLM. Avec la référence CPU mesurée, cela peut dégrader fortement l’expérience conversationnelle.
3. **Fiabilité du modèle** : les résultats SA-33/SA-34 montrent que le modèle local est utile pour la compréhension et les sorties structurées, mais ne justifient pas de lui confier les décisions d’outils et les transitions critiques.
4. **Responsabilité institutionnelle** : une préinscription, un email officiel ou un rendez-vous doit être contrôlé par le backend et confirmé par un acteur autorisé.
5. **Testabilité** : un routeur déterministe permet de vérifier les transitions, de reproduire les erreurs et de mesurer précisément la qualité.

L’autonomie reste possible à l’intérieur d’un workflow, dans un périmètre borné. Par exemple, le workflow d’orientation peut proposer la prochaine question à poser, mais le backend valide les données, calcule le score et contrôle les prérequis.

**Révision 2 : pourquoi un ReAct borné est retenu alors qu’un ReAct libre est rejeté.** Les raisons ci-dessus visent un agent qui choisit librement ses actions et ses transitions. La boucle retenue n’en a aucune : elle n’existe que dans les workflows Orientation et RAG, n’accède qu’aux outils de lecture autorisés, s’arrête après 3 étapes et passe chaque proposition par l’exécuteur. Elle apporte ce que le mode direct ne sait pas faire (questions composées, RAG correctif) tout en gardant la latence, la testabilité et la responsabilité institutionnelle sous contrôle.

### 18.3 Répartition des décisions

| Décision / traitement | LLM | Backend Python | Validation humaine |
|---|---|---|---|
| Comprendre l’intention | Propose une intention et un score de confiance | Valide le schéma et applique le seuil | Clarification si ambigu |
| Extraire le profil | Propose les champs détectés | Valide les types, plages et cohérence ; persiste | Candidat confirme le récapitulatif |
| Calculer l’orientation | Explique les résultats | Applique filtres, pondérations et scoring | Responsable académique confirme ou ajuste selon le processus retenu |
| Répondre sur les programmes | Rédige à partir des passages fournis | Recherche, classe, vérifie sources et citations | Escalade si information officielle absente ou contradictoire |
| Choisir le mode (direct ou ReAct) | Ne décide pas | `ModeRouter` (règles) | Le responsable peut désactiver ReAct |
| Choisir l’outil suivant en ReAct | Propose un outil de lecture et ses arguments | Valide rôle, workflow, configuration, schéma, dédoublonnage, bornes ; exécute | Configuration des outils par le responsable (SA-67) |
| Préparer une préinscription | Peut reformuler le récapitulatif | Vérifie les conditions, prépare et exécute après confirmation | Candidat confirme explicitement |
| Générer un QCM | Propose des questions structurées | Valide le QCM, stocke la version et corrige | Responsable valide le modèle pédagogique si nécessaire |
| Synthétiser les résultats | Produit une synthèse | Calcule et conserve les scores exacts | Responsable d’entretien interprète et décide |
| Rendez-vous / email officiel | Peut rédiger le texte proposé | Vérifie disponibilité, droits, consentement et envoi | Confirmation du candidat ou du responsable selon l’action |
| Admission finale | Ne décide pas | Applique les règles et enregistre la décision autorisée | Décision de l’autorité compétente |

### 18.4 Décisions techniques à confirmer

| Sujet | Proposition actuelle | À confirmer |
|---|---|---|
| Checkpointer | PostgreSQL en environnement persistant | Compatibilité avec la version LangGraph et stratégie de rétention |
| Embeddings | Modèle multilingue (`bge-m3` ou `multilingual-e5`) | Modèle exact, dimension, licence, latence et ressources CPU |
| Retrieval | pgvector + recherche plein texte + RRF | Paramètres, index et seuils après évaluation |
| Reranker | Optionnel, phase 2 | Nécessité démontrée par Recall@K et qualité finale |
| LLM | Réutiliser `llm_service`, Ollama ou fournisseur compatible | Modèle et fournisseur selon coût, confidentialité et latence |
| Scheduler | APScheduler pour prototype isolé | File de tâches et workers dédiés selon le volume |
| Observabilité | OpenTelemetry et/ou Langfuse | Hébergement, politique de données et coûts |
| Streaming | Désactivé pour réponses officielles non validées | Activation limitée aux réponses à faible risque |
| Seuil d’intention | 0,6 initial | Calibration sur les données SA-33/SA-34 |
| Seuil RAG | À calibrer | Courbe précision/rappel sur corpus représentatif |
| Bornes ReAct | 3 étapes, 45 s, outils de niveau 0 | À ajuster selon les mesures p95 et la couverture des questions composées |
| Déclencheurs ReAct | Questions à plusieurs besoins, orientation + détails, RAG insuffisant | Calibration sur un jeu de questions composées |
| Fraîcheur | `FRAICHEUR_JOURS = 30`, cache 24 h, délai 8 s, veille nocturne | Ajuster selon la fréquence réelle des changements sur les sites |

### 18.5 Hypothèses et limites

- Les noms de tables et de services doivent être vérifiés dans le dépôt avant implémentation.
- Les squelettes Python et SQL sont des contrats de conception ; ils ne sont pas présentés comme du code testé.
- Les objectifs chiffrés de qualité sont des cibles proposées, à valider avec l’encadrant.
- Les latences du tableau comparatif sont des estimations, pas des mesures comparatives des six architectures.
- Le choix du modèle d’embedding et sa dimension doivent être fixés avant la migration Alembic.
- Les workflows et actions doivent être activés progressivement derrière des fonctionnalités contrôlées si nécessaire.

### 18.6 Critères d’acceptation de SA-61

SA-61 peut être considérée comme terminée lorsque :

- [ ] les alternatives architecturales sont comparées selon complexité, coût, performance et adéquation au projet ;
- [ ] l’architecture retenue et ses raisons sont documentées ;
- [ ] les responsabilités LLM / backend / validation humaine sont explicites ;
- [ ] le contrat `AgentState` et les transitions du superviseur sont définis ;
- [ ] la séparation checkpointer / PostgreSQL métier / pgvector est documentée ;
- [ ] le cycle `prepare → interrupt → execute` et l’idempotence sont spécifiés ;
- [ ] les garde-fous RAG, les citations et le fallback sont décrits ;
- [ ] la gestion linguistique tunisien/Arabizi est intégrée sans conditionner le routage à la langue ;
- [ ] le suivi asynchrone, ses règles et ses limites multi-workers sont documentés ;
- [ ] les métriques, tests et seuils proposés sont identifiés ;
- [ ] le plan de mise en œuvre et les décisions restant à confirmer sont validés par l’équipe ;
- [ ] (révision 2) le router à deux niveaux et la boucle ReAct bornée sont spécifiés, avec leurs bornes, leurs déclencheurs et leurs métriques.

---

## Annexe A — Glossaire

| Terme | Définition dans ce projet |
|---|---|
| Agentic AI | Architecture dans laquelle des composants intelligents poursuivent un objectif à travers un état, des outils et une orchestration contrôlée |
| Superviseur | Composants qui comprennent l’intention, lisent l’état métier et sélectionnent un workflow |
| Router | Fonction déterministe qui aiguille une demande : vers un workflow (niveau 1), puis vers un mode d’exécution direct ou ReAct (niveau 2) |
| Tool calling | Capacité de l’agent à appeler un outil métier (fonction contrôlée) au lieu de produire l’information lui-même ; base du mode direct et du mode ReAct |
| ReAct | *Reason + Act* : boucle pensée → action (outil) → observation, répétée jusqu’à pouvoir répondre ; ici bornée à 3 étapes et aux outils de lecture |
| RAG correctif | Variante du RAG où l’agent évalue les passages trouvés et, s’ils sont insuffisants, cherche une autre source avant de répondre |
| Vérification de fraîcheur | Contrôle qu’une information volatile issue d’une source ancienne correspond toujours au site officiel ; comparaison en code, divergence validée par un humain |
| Veille | Tâche planifiée qui relit les sites officiels, détecte les changements et met l’index à jour |
| Workflow | Parcours métier orchestré, avec transitions explicites et résultats typés |
| Checkpointer | Mécanisme LangGraph de sauvegarde et de reprise de l’état d’exécution |
| Human-in-the-loop | Validation explicite d’un humain avant une opération qui l’exige |
| `interrupt()` | Suspension d’un graphe LangGraph en attente d’une entrée externe |
| Idempotence | Propriété garantissant qu’une même opération rejouée ne produit pas plusieurs effets |
| RAG | Génération augmentée par récupération de passages documentaires |
| RRF | Reciprocal Rank Fusion, méthode de fusion de classements issus de plusieurs recherches |
| Groundedness | Degré auquel les affirmations d’une réponse sont soutenues par les sources disponibles |
| Outbox | Table transactionnelle contenant les événements à traiter ou à envoyer de façon asynchrone |

## Annexe B — Références internes du projet

- SA-33 : mesures et évaluation du modèle / des réponses LLM, à utiliser comme référence de performance lorsqu’elles sont disponibles dans le dépôt.
- SA-34 : évaluation de la compréhension du français, du dialecte tunisien, de l’Arabizi et du code-switching.
- SA-61 : choix et justification de l’architecture agentique.
- `llm_service`, `chat_service`, `memoire_service`, `quota_service` : services existants à auditer et réutiliser selon leurs responsabilités réelles.
- `services/extraction` : chaîne d’extraction documentaire existante à réutiliser pour l’ingestion RAG.

> **Note d’implémentation :** avant de copier les squelettes dans le backend, vérifier les modèles SQLAlchemy, les noms exacts des colonnes, les versions des dépendances et les signatures des services déjà présents. Cette documentation fixe les contrats et les responsabilités ; elle ne remplace pas les tests d’intégration.
