"""Tests de la boucle ReAct bornée (architecture révision 2, §5.5)."""

import json
from types import SimpleNamespace

import pytest
from pydantic import Field

from app.agents.mode_router import BESOIN_ADMISSION, BESOIN_ORIENTATION, BESOIN_TARIFS
from app.agents.react import (
    ARRET_BESOINS_COUVERTS,
    ARRET_CLARIFICATION,
    ARRET_ERREUR,
    ARRET_MAX_ETAPES,
    ARRET_REPETITION,
    ARRET_TERMINE,
    ReActLoop,
)
from app.agents.selector.schemas import ToolPlan
from app.agents.selector.selector import ToolSelector
from app.agents.tools.base import (
    NiveauAction,
    OutilEntree,
    StatutOutil,
    ToolContext,
    ToolResult,
    ToolSpec,
)
from app.agents.tools.builtin import ROLE_VISITEUR, WF_RAG, construire_registre
from app.agents.tools.executor import ToolExecutor
from app.agents.tools.registry import ToolRegistry


# ----------------------------------------------------------------------------- outils de test

class ArgsFormation(OutilEntree):
    formation: str = Field(description="Nom de la formation")


class ArgsVides(OutilEntree):
    pass


APPELS: list[tuple[str, dict]] = []


def _outil(nom, schema, reponse):
    def handler(ctx, args):
        APPELS.append((nom, args.model_dump()))
        return reponse(args)

    return ToolSpec(
        nom=nom,
        description=f"Outil de test {nom}.",
        exemples=("Exemple.",),
        schema_entree=schema,
        niveau=NiveauAction.LECTURE,
        roles_autorises=frozenset({"candidat"}),
        workflows=frozenset({"rag", "orientation"}),
        timeout_s=5.0,
        handler=handler,
    )


@pytest.fixture
def registre():
    APPELS.clear()
    r = ToolRegistry()
    r.enregistrer(_outil("recommander_formations", ArgsVides,
                         lambda a: ToolResult.ok("recommander_formations",
                                                 {"recommandations": [{"formation": "Licence informatique"}]})))
    r.enregistrer(_outil("consulter_tarifs", ArgsFormation,
                         lambda a: ToolResult.ok("consulter_tarifs", {"formation": a.formation, "frais": "4800 TND"})))
    r.enregistrer(_outil("consulter_conditions_admission", ArgsFormation,
                         lambda a: ToolResult.vide("consulter_conditions_admission", "Aucune condition publiée.")))
    return r


@pytest.fixture
def contexte():
    return ToolContext(db=None, role="candidat", utilisateur_id=1, candidat_id=None, session_id=None,
                       conversation_id=10, workflow="orientation", trace_id="trace-react")


class FauxSelecteur:
    """Sélecteur scénarisé : renvoie les plans prévus, dans l'ordre."""

    def __init__(self, plans):
        self.plans = list(plans)
        self.observations_recues = []

    def selectionner(self, question, role, workflow):
        return self.plans.pop(0)

    def selectionner_suivant(self, question, role, workflow, observations, besoins_restants):
        self.observations_recues.append((observations, besoins_restants))
        plan = self.plans.pop(0)
        if isinstance(plan, Exception):
            raise plan
        return plan


def outil(nom, **arguments):
    return ToolPlan(decision="outil", outil=nom, arguments=arguments, raison="test")


AUCUN = ToolPlan(decision="aucun", raison="assez d'informations")


def boucle(registre, plans, **kw):
    selecteur = FauxSelecteur(plans)
    return ReActLoop(selecteur, ToolExecutor(registre), **kw), selecteur


# ----------------------------------------------------------------------------- boucle

def test_question_composee_deux_outils_puis_arret_anticipe(registre, contexte):
    loop, selecteur = boucle(registre, [
        outil("recommander_formations"),
        outil("consulter_tarifs", formation="Licence informatique"),
        AUCUN,   # ne doit jamais être demandé : besoins couverts avant
    ])
    trace = loop.executer("bac info 14, quoi faire et combien ça coûte ?", contexte,
                          besoins=frozenset({BESOIN_ORIENTATION, BESOIN_TARIFS}))

    assert [e.plan.outil for e in trace.etapes] == ["recommander_formations", "consulter_tarifs"]
    assert trace.raison_arret == ARRET_BESOINS_COUVERTS
    assert trace.besoins_couverts == {BESOIN_ORIENTATION, BESOIN_TARIFS}
    # L'étape 2 a reçu l'observation de l'étape 1 et le besoin restant.
    observations, restants = selecteur.observations_recues[0]
    assert observations[0]["outil"] == "recommander_formations"
    assert "Licence informatique" in observations[0]["donnees"]
    assert restants == [BESOIN_TARIFS]


def test_le_selecteur_peut_terminer(registre, contexte):
    loop, _ = boucle(registre, [outil("consulter_tarifs", formation="Licence"), AUCUN])
    trace = loop.executer("prix et conditions ?", contexte,
                          besoins=frozenset({BESOIN_TARIFS, BESOIN_ADMISSION}))
    assert len(trace.etapes) == 1 and trace.raison_arret == ARRET_TERMINE


def test_nombre_d_etapes_borne(registre, contexte):
    loop, _ = boucle(registre, [
        outil("consulter_conditions_admission", formation="A"),
        outil("consulter_conditions_admission", formation="B"),
        outil("consulter_conditions_admission", formation="C"),
        outil("consulter_conditions_admission", formation="D"),
    ], max_etapes=3)
    trace = loop.executer("conditions et prix ?", contexte,
                          besoins=frozenset({BESOIN_ADMISSION, BESOIN_TARIFS}))
    assert len(trace.etapes) == 3
    assert trace.raison_arret == ARRET_MAX_ETAPES


def test_le_meme_appel_n_est_jamais_repete(registre, contexte):
    loop, _ = boucle(registre, [
        outil("consulter_conditions_admission", formation="A"),
        outil("consulter_conditions_admission", formation="A"),
    ])
    trace = loop.executer("conditions et prix ?", contexte,
                          besoins=frozenset({BESOIN_ADMISSION, BESOIN_TARIFS}))
    assert len(trace.etapes) == 1 and trace.raison_arret == ARRET_REPETITION
    assert len(APPELS) == 1


def test_un_outil_non_autorise_est_refuse_par_l_executeur(registre, contexte):
    loop, _ = boucle(registre, [outil("supprimer_dossier"), AUCUN])
    trace = loop.executer("prix et conditions ?", contexte,
                          besoins=frozenset({BESOIN_TARIFS, BESOIN_ADMISSION}))
    assert trace.etapes[0].resultat.statut is StatutOutil.REFUSE
    assert APPELS == []                      # rien n'a été exécuté


def test_clarification_arrete_la_boucle(registre, contexte):
    question = ToolPlan(decision="clarification", raison="formation inconnue",
                        question_clarification="Pour quelle formation ?")
    loop, _ = boucle(registre, [question])
    trace = loop.executer("prix et conditions ?", contexte,
                          besoins=frozenset({BESOIN_TARIFS, BESOIN_ADMISSION}))
    assert trace.raison_arret == ARRET_CLARIFICATION and trace.etapes == []
    assert [o.plan.decision for o in trace.orchestrations()] == ["clarification"]


def test_panne_du_llm_garde_les_observations_obtenues(registre, contexte):
    loop, _ = boucle(registre, [outil("consulter_tarifs", formation="Licence"), RuntimeError("LLM arrêté")])
    trace = loop.executer("prix et conditions ?", contexte,
                          besoins=frozenset({BESOIN_TARIFS, BESOIN_ADMISSION}))
    assert trace.raison_arret == ARRET_ERREUR
    assert [o.resultat.outil for o in trace.orchestrations()] == ["consulter_tarifs"]


def test_journal_sans_donnees_personnelles(registre, contexte):
    loop, _ = boucle(registre, [outil("consulter_tarifs", formation="Licence"), AUCUN])
    journal = loop.executer("prix ?", contexte, besoins=frozenset({BESOIN_TARIFS, BESOIN_ADMISSION})).journal()
    assert journal["etapes"] == [{"numero": 1, "decision": "outil", "outil": "consulter_tarifs",
                                  "statut": "ok", "duree_ms": journal["etapes"][0]["duree_ms"]}]
    assert "question" not in json.dumps(journal)


def test_max_etapes_invalide():
    with pytest.raises(ValueError):
        ReActLoop(FauxSelecteur([]), ToolExecutor(ToolRegistry()), max_etapes=0)


# ----------------------------------------------------------------------------- sélecteur : étape suivante

def test_selectionner_suivant_utilise_les_observations(monkeypatch):
    messages_envoyes = []

    def faux_llm(messages, **kwargs):
        messages_envoyes.append(messages)
        assert kwargs.get("format_json") is True        # mode JSON demandé au LLM
        return SimpleNamespace(tronquee=False, texte=json.dumps({
            "decision": "outil", "outil": "consulter_tarifs",
            "arguments": {"formation": "licence informatique"},
            "raison": "Le prix reste à obtenir.", "question_clarification": None}))

    monkeypatch.setattr("app.agents.selector.selector.llm_service.appeler_llm", faux_llm)
    plan = ToolSelector(construire_registre()).selectionner_suivant(
        question="formations et prix ?", role=ROLE_VISITEUR, workflow=WF_RAG,
        observations=[{"etape": 1, "outil": "lister_formations", "statut": "ok", "donnees": "[...]"}],
        besoins_restants=["tarifs"])

    assert plan.outil == "consulter_tarifs"
    contenu = json.loads(messages_envoyes[0][1]["content"])
    assert contenu["besoins_restants"] == ["tarifs"]
    assert contenu["informations_deja_obtenues"][0]["outil"] == "lister_formations"
    assert "ReAct" in messages_envoyes[0][0]["content"]


def test_selectionner_suivant_refuse_un_json_invalide(monkeypatch):
    from app.agents.selector.selector import SelectionInvalide

    monkeypatch.setattr("app.agents.selector.selector.llm_service.appeler_llm",
                        lambda messages, **kwargs: SimpleNamespace(tronquee=False, texte="pas du json"))
    with pytest.raises(SelectionInvalide):
        ToolSelector(construire_registre()).selectionner_suivant(
            question="?", role=ROLE_VISITEUR, workflow=WF_RAG, observations=[], besoins_restants=[])