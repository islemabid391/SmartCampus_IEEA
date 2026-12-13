"""Tests unitaires sur extraction_matieres.py (SA-70)."""

from decimal import Decimal

from app.services.extraction_matieres import valider_matieres


def test_extrait_json_entoure_de_texte_et_markdown():
    """Retrouve et valide un objet JSON entouré de texte et d'un bloc markdown."""
    texte_source = "Algorithmique Avancée (6 ECTS, 48h) - Note : 15/20"
    reponse_llm = """Voici le résultat extrait :
    ```json
    {
    "matieres": [
        {
        "intitule": "Algorithmique Avancée",
        "description": "Graphes et programmation dynamique",
        "credits": 6,
        "volume_horaire": 48,
        "note": 15
        }
    ]
    }
    Bon courage."""
    matieres = valider_matieres(reponse_llm, texte_source)
    assert len(matieres) == 1
    assert matieres[0]["intitule"] == "Algorithmique Avancée"
    assert matieres[0]["description"] == "Graphes et programmation dynamique"
    assert matieres[0]["credits"] == Decimal("6")
    assert matieres[0]["volume_horaire"] == Decimal("48")
    assert matieres[0]["note"] == Decimal("15")
    assert matieres[0]["confiance"] == "haute"

def test_nettoie_nombres_virgules_et_valeurs_aberrantes():
    """Nettoie les virgules décimales et rejette les valeurs négatives ou hors bornes."""
    texte_source = "Bases de Données Relationnelles : 4,5 ECTS, 36,5h, note 12,5/20"
    reponse_llm = """{
        "matieres": [
            {
                "intitule": "Bases de Données Relationnelles",
                "credits": "4,5",
                "volume_horaire": "36,5",
                "note": "12,5"
            },
    
            {
                "intitule": "Bases de Données Relationnelles",
                "credits": "-3",
                "volume_horaire": "99999",
                "note": "28"
            }
        ]
    }"""

    matieres = valider_matieres(reponse_llm, texte_source)
    assert len(matieres) == 1
    assert matieres[0]["credits"] == Decimal("4.5")
    assert matieres[0]["volume_horaire"] == Decimal("36.5")
    assert matieres[0]["note"] == Decimal("12.5")

def test_supprime_doublons_identiques():
    """Déduplique les matières identiques (même intitulé, crédits et volume horaire)."""
    texte_source = "Systèmes d'Exploitation - 5 ECTS - 42h - 14/20"
    reponse_llm = """{
        "matieres": [
        {"intitule": "Systèmes d'Exploitation", "credits": 5, "volume_horaire": 42, "note": 14},
        {"intitule": "Systèmes d'Exploitation", "credits": 5, "volume_horaire": 42, "note": 14}
    ]
    }"""
    matieres = valider_matieres(reponse_llm, texte_source)
    assert len(matieres) == 1
def test_marque_confiance_faible_si_intitule_absent_du_texte_source():
    """Marque en confiance 'faible' une matière absente du texte source."""
    texte_source = "Réseaux Informatiques - 4 ECTS - 30h"
    reponse_llm = """{
        "matieres": [
            {
                "intitule": "Intelligence Artificielle Quantique",
                "credits": 6,
                "volume_horaire": 50,
                "note": 18
            }
        ]
    }"""
    matieres = valider_matieres(reponse_llm, texte_source)
    assert len(matieres) == 1
    assert matieres[0]["confiance"] == "faible"
def test_reponse_llm_invalide_renvoie_liste_vide():
    """Renvoie une liste vide si la réponse du LLM ne contient aucun JSON valide."""
    matieres = valider_matieres("Réponse non structurée sans JSON valide", "Algèbre linéaire")
    assert matieres == []