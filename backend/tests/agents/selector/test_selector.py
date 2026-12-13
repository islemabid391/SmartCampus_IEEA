from app.agents.selector.rules import selection_par_regles


def test_salutation_sans_outil():
    plan = selection_par_regles("Bonjour")

    assert plan is not None
    assert plan.decision == "aucun"


def test_tarif_demande_formation():
    plan = selection_par_regles("9adech les frais ?")

    assert plan is not None
    assert plan.decision == "clarification"


def test_catalogue_formations():
    plan = selection_par_regles(
        "Je veux voir les formations disponibles"
    )

    assert plan is not None
    assert plan.decision == "outil"
    assert plan.outil == "lister_formations"


def test_question_non_reconnue():
    plan = selection_par_regles(
        "Est-ce que je peux continuer mes études ?"
    )

    assert plan is None
    
    
def test_tarif_avec_formation_delegate_au_llm():
    plan = selection_par_regles(
        "9adech les frais mta3 l'ingenieur ?"
    )

    assert plan is None


def test_admission_avec_formation_delegate_au_llm():
    plan = selection_par_regles(
        "Quelles sont les conditions d'admission en licence informatique ?"
    )

    assert plan is None


def test_passer_seul_ne_declenche_pas_une_passerelle():
    plan = selection_par_regles(
        "Est-ce que je peux passer ?"
    )

    assert plan is None


def test_passerelle_sans_formation_demande_clarification():
    plan = selection_par_regles(
        "Je veux connaître les passerelles possibles"
    )

    assert plan is not None
    assert plan.decision == "clarification"


def test_passerelle_avec_formation_delegate_au_llm():
    plan = selection_par_regles(
        "Quelles passerelles depuis la licence informatique ?"
    )

    assert plan is None


def test_changer_de_filiere_sans_precision():
    plan = selection_par_regles(
        "Je veux changer de filiere"
    )

    assert plan is not None
    assert plan.decision == "clarification"



# --- SA-65 : filtres du catalogue reconnus sans LLM ------------------------------------

def test_catalogue_avec_etablissement_et_cycle():
    plan = selection_par_regles("Quelles formations proposez-vous à l'ISB ?")
    assert plan.outil == "lister_formations" and plan.arguments == {"etablissement": "ISB"}
    plan = selection_par_regles("les formations de licence à l'IIT")
    assert plan.arguments == {"etablissement": "IIT", "cycle": "licence"}
    plan = selection_par_regles("chnowa el formations elli 3andkom ?")
    assert plan.outil == "lister_formations" and plan.arguments == {}


def test_catalogue_avec_domaine_laisse_au_llm():
    # le domaine (informatique, génie civil...) est extrait par le LLM dans « recherche »
    assert selection_par_regles("Quelles formations en informatique ?") is None
    assert selection_par_regles("formations en génie civil à l'ISA") is None