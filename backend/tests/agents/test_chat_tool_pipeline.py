
import json
from types import SimpleNamespace

import pytest
from pydantic import Field

from app.agents.decision import decider_execution
from app.agents.react import ReActEtape, ReActResultat
from app.agents.router import WorkflowId
from app.agents.selector.schemas import ToolPlan
from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    SourceRef,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.registry import ToolRegistry
from app.services import chat_service


class ArgumentsTest(OutilEntree):
    formation: str = Field(
        description="Nom de la formation à consulter."
    )


def installer_outil_test(monkeypatch, contexte_capture):
    """Installe un registre de test avec un vrai handler exécuté."""

    registre = ToolRegistry()

    def handler(contexte, arguments):
        contexte_capture["contexte"] = contexte

        return ToolResult.ok(
            "consulter_test",
            {
                "formation": arguments.formation,
                "description": "Formation de test",
            },
            [
                SourceRef(
                    type="formation",
                    id=12,
                    libelle="Formation de test",
                )
            ],
        )

    registre.enregistrer(
        ToolSpec(
            nom="consulter_test",
            description="Consulte une formation de test.",
            exemples=("Donne la fiche de la formation.",),
            schema_entree=ArgumentsTest,
            niveau=NiveauAction.LECTURE,
            roles_autorises=frozenset({"visiteur", "candidat"}),
            workflows=frozenset({"rag"}),
            timeout_s=5.0,
            handler=handler,
        )
    )

    class FauxSelector:
        def __init__(self, registre_recu):
            assert registre_recu is registre

        def selectionner(self, question, role, workflow):
            contexte_capture["selection"] = {
                "question": question,
                "role": role,
                "workflow": workflow,
            }

            return ToolPlan(
                decision="outil",
                outil="consulter_test",
                arguments={"formation": "Prépa"},
                raison="Consultation de la formation.",
            )

    monkeypatch.setattr(
        chat_service,
        "construire_registre",
        lambda *args: registre,
    )
    monkeypatch.setattr(
        chat_service,
        "ToolSelector",
        FauxSelector,
    )


@pytest.mark.parametrize(
    ("utilisateur_id", "session", "role_attendu", "session_attendue"),
    [
        (
            None,
            SimpleNamespace(id=35),
            "visiteur",
            35,
        ),
        (
            42,
            None,
            "candidat",
            None,
        ),
    ],
)
def test_selection_execution_et_contexte_securise(
    monkeypatch,
    utilisateur_id,
    session,
    role_attendu,
    session_attendue,
):
    capture = {}
    installer_outil_test(monkeypatch, capture)

    conversation = SimpleNamespace(
        id=20,
        utilisateur_id=utilisateur_id,
    )

    supervision = SimpleNamespace(
        decision=SimpleNamespace(workflow=WorkflowId.RAG)
    )

    trace = chat_service._executer_boucle(
        question="Consulte la formation Prépa.",
        db=object(),
        conversation=conversation,
        session=session,
        supervision=supervision,
        decision=decider_execution(supervision.decision, "Consulte la formation Prépa."),
    )
    [orchestration] = trace.orchestrations()

    # Le sélecteur a bien reçu le rôle et le workflow du backend.
    assert capture["selection"]["role"] == role_attendu
    assert capture["selection"]["workflow"] == "rag"

    # Le vrai executor a exécuté le handler.
    resultat = orchestration.resultat

    assert resultat is not None
    assert resultat.utilisable
    assert resultat.donnees["formation"] == "Prépa"

    # L'identité et la session viennent du backend.
    contexte = capture["contexte"]

    assert contexte.utilisateur_id == utilisateur_id
    assert contexte.candidat_id is None
    assert contexte.session_id == session_attendue
    assert contexte.conversation_id == conversation.id
    assert contexte.role == role_attendu

    # Le résultat officiel et sa source sont transmis à la génération.
    contexte_officiel, observation = (
        chat_service.preparer_contextes_orchestration(orchestration)
    )

    assert contexte_officiel is not None
    assert observation is None

    donnees = json.loads(contexte_officiel)

    assert donnees["outil"] == "consulter_test"
    assert donnees["donnees"]["formation"] == "Prépa"
    assert donnees["sources"][0]["id"] == 12

    messages = chat_service.construire_messages(
        question="Consulte la formation Prépa.",
        historique=[],
        contexte_officiel=contexte_officiel,
    )

    assert "Formation de test" in messages[0]["content"]
    assert "CONTEXTE OFFICIEL" in messages[0]["content"]


def test_aucun_outil_dans_workflow_clarification(monkeypatch):
    """Le workflow de clarification ne doit pas instancier le sélecteur."""

    def registre_interdit():
        raise AssertionError(
            "Aucun registre ne doit être construit pour une clarification."
        )

    monkeypatch.setattr(
        chat_service,
        "construire_registre",
        registre_interdit,
    )

    supervision = SimpleNamespace(
        decision=SimpleNamespace(
            workflow=WorkflowId.CLARIFICATION
        )
    )

    resultat = chat_service._executer_boucle(
        question="Je ne sais pas.",
        db=object(),
        conversation=SimpleNamespace(id=1, utilisateur_id=None),
        session=SimpleNamespace(id=2),
        supervision=supervision,
        decision=decider_execution(supervision.decision, "Je ne sais pas."),
    )

    assert resultat is None


def test_resultat_vide_ne_devient_pas_contexte_officiel():
    """Un résultat VIDE ne doit jamais être injecté comme source officielle."""

    from app.agents.orchestrator import OrchestrationResult

    resultat = ToolResult.vide(
        "consulter_tarifs",
        "Aucun tarif publié pour cette formation.",
    )

    orchestration = OrchestrationResult(
        plan=ToolPlan(
            decision="outil",
            outil="consulter_tarifs",
            arguments={"formation": "Prépa"},
        ),
        resultat=resultat,
    )

    contexte_officiel, observation = (
        chat_service.preparer_contextes_orchestration(orchestration)
    )

    assert contexte_officiel is None
    assert observation is not None
    assert "aucune donnée publiée" in observation.lower()

def test_repondre_transmet_resultat_outil_au_llm(monkeypatch):
    from app.agents.orchestrator import OrchestrationResult
    from app.agents.router import (
        DossierSnapshot,
        EtapeDossier,
        Intent,
        IntentResult,
        RouteDecision,
    )
    from app.agents.supervisor import SupervisionResult
    from app.services.llm_service import LLMReponse

    supervision = SupervisionResult(
        intent=IntentResult(
            intent=Intent.QUESTION_PROGRAMME,
            confidence=0.99,
        ),
        dossier=DossierSnapshot(
            etape=EtapeDossier.PROFIL_OK,
        ),
        decision=RouteDecision(
            workflow=WorkflowId.RAG,
            raison="question_programme",
        ),
    )

    class FauxSupervisor:
        def __init__(self, db):
            pass

        def traiter(self, question, utilisateur_id=None, memoire=None):
            return supervision

    orchestration = OrchestrationResult(
        plan=ToolPlan(
            decision="outil",
            outil="consulter_test",
            arguments={"formation": "Prépa"},
        ),
        resultat=ToolResult.ok(
            "consulter_test",
            {"formation": "Prépa", "description": "Description vérifiée"},
            [
                SourceRef(
                    type="formation",
                    id=12,
                    libelle="Prépa",
                )
            ],
        ),
    )

    appels_generation = []

    def faux_llm(messages):
        appels_generation.append(messages)
        return LLMReponse(
            texte="Voici les informations de la formation.",
            modele="modele-test",
            finish_reason="stop",
            tokens_entree=10,
            tokens_sortie=10,
            duree_ms=20,
        )

    monkeypatch.setattr(
        chat_service,
        "AgentSupervisor",
        FauxSupervisor,
    )
    monkeypatch.setattr(
        chat_service,
        "_executer_boucle",
        lambda **kwargs: ReActResultat(etapes=[ReActEtape(1, orchestration.plan, orchestration.resultat)]),
    )
    monkeypatch.setattr(
        chat_service,
        "get_historique",
        lambda db, conversation: [],
    )
    monkeypatch.setattr(
        chat_service,
        "get_memoire",
        lambda conversation: {},
    )
    monkeypatch.setattr(
        chat_service,
        "ajouter_message",
        lambda db, session, conversation, role, contenu, **kwargs: (
            SimpleNamespace(role=role, contenu=contenu)
        ),
    )
    monkeypatch.setattr(
        chat_service.llm_service,
        "appeler_llm",
        faux_llm,
    )
    # Ce test vérifie l'appel de génération : la détection des besoins par LLM
    # (testée dans test_besoins.py) est désactivée pour ne compter que cet appel.
    monkeypatch.setattr(chat_service.settings, "agent_besoins_llm_actif", False)

    conversation = SimpleNamespace(
        id=10,
        utilisateur_id=None,
    )

    reponse, resultat = chat_service.repondre(
        db=object(),
        conversation=conversation,
        question="Présente-moi la prépa.",
        session=None,
    )

    assert reponse.role == "assistant"
    assert resultat.texte == "Voici les informations de la formation."

    assert len(appels_generation) == 1

    systeme = appels_generation[0][0]["content"]

    assert "CONTEXTE OFFICIEL" in systeme
    assert "Description vérifiée" in systeme
    assert "Prépa" in systeme
    assert '"id": 12' in systeme
