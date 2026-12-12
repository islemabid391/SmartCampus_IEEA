"""Tests SA-58 : mesures de qualité du RAG (fonctions pures)."""
from types import SimpleNamespace

from app.services.evaluation_rag import (
    analyse_seuils, couverture_decoupage, evaluer_recherche, juger_reponse, metriques_recherche, source_attendue,
)

QUESTION = {
    "id": "Q1", "comportement_attendu": "repondre", "mots_cles": ["oui|accept", "mécatronique"],
    "mots_interdits": ["non, impossible"], "preuves": ["mécatronique"],
    "documents_attendus": [{"fichier": "Criteres.pdf", "pages": [2], "passage": "…"}],
}
SANS_REPONSE = {"id": "Q2", "comportement_attendu": "reconnaitre_limite", "mots_cles": ["pas d'information"],
                "mots_interdits": ["\\d+ TND"], "preuves": [], "documents_attendus": []}


def _p(fichier, page, texte, score):
    return SimpleNamespace(texte=texte, score=score,
                           source={"nom_fichier": fichier, "page_debut": page, "page_fin": page})


def test_source_attendue_fichier_et_page():
    assert source_attendue({"nom_fichier": "Criteres.pdf", "page_debut": 2, "page_fin": 2}, QUESTION)
    assert not source_attendue({"nom_fichier": "Criteres.pdf", "page_debut": 3, "page_fin": 3}, QUESTION)
    assert not source_attendue({"nom_fichier": "Autre.pdf", "page_debut": 2, "page_fin": 2}, QUESTION)
    assert source_attendue({"nom_fichier": "Criteres.pdf", "page_debut": None, "page_fin": None}, QUESTION)


def test_rang_de_la_source_et_du_contenu():
    passages = [_p("Autre.pdf", 1, "rien", 0.8), _p("Criteres.pdf", 3, "autre page", 0.7),
                _p("Criteres.pdf", 2, "Mécatronique : oui", 0.6)]
    r = evaluer_recherche(QUESTION, passages)
    assert (r.rang_source, r.rang_contenu, r.meilleur_score) == (3, 3, 0.8)
    vide = evaluer_recherche(QUESTION, [])
    assert vide.rang_source is None and vide.meilleur_score is None


def test_metriques_hit_et_mrr():
    from app.services.evaluation_rag import ResultatRecherche as R
    m = metriques_recherche([R("a", 1, 1, .9, 5), R("b", 4, 4, .8, 5), R("c", None, None, .7, 5)])
    assert m.hit_source[1] == 1 / 3 and m.hit_source[5] == 2 / 3
    assert abs(m.mrr - (1 + 0.25) / 3) < 1e-9
    assert metriques_recherche([]).nb_questions == 0


def test_seuils_rappel_et_abstention():
    from app.services.evaluation_rag import ResultatRecherche as R
    avec = [R("a", 1, 1, 0.8, 3), R("b", 1, 1, 0.5, 3)]
    sans = [R("c", None, None, 0.45, 3), R("d", None, None, 0.7, 3)]
    ligne = {l["seuil"]: l for l in analyse_seuils(avec, sans, seuils=(0.0, 0.6))}
    assert ligne[0.0]["rappel"] == 1 and ligne[0.0]["abstention"] == 0
    assert ligne[0.6]["rappel"] == 0.5 and ligne[0.6]["abstention"] == 0.5


def test_couverture_du_decoupage():
    chunks = [{"fichier": "Criteres.pdf", "texte": "licence en Mécatronique"},
              {"fichier": "Autre.pdf", "texte": "mécatronique ailleurs"}]
    assert couverture_decoupage(QUESTION, chunks) == {
        "dans_le_corpus": True, "dans_un_passage": True, "multi_passages": False}
    q2 = {**QUESTION, "preuves": ["mécatronique", "logistique"]}
    c = couverture_decoupage(q2, chunks + [{"fichier": "Criteres.pdf", "texte": "logistique"}])
    assert c["dans_le_corpus"] and not c["dans_un_passage"]


def test_jugement_des_reponses():
    assert juger_reponse(QUESTION, "Oui, la licence en Mécatronique est acceptée.")["reussi"]
    assert not juger_reponse(QUESTION, "Oui mécatronique, mais non, impossible.")["reussi"]
    assert not juger_reponse(QUESTION, "")["reussi"]
    assert juger_reponse(SANS_REPONSE, "Je n'ai pas d'information sur ce point.")["reussi"]
    assert not juger_reponse(SANS_REPONSE, "Le prix est de 6000 TND.")["reussi"]


def test_refus_sur_le_mauvais_sujet_est_un_echec():
    """SA-58 : « Je n'ai pas la durée… » en réponse à une question sur les frais ne vaut rien."""
    q = {**SANS_REPONSE, "mots_cles": ["n'ai pas"], "sujet": ["frais|scolarit[ée]"]}
    assert juger_reponse(q, "Je n'ai pas le montant des frais de scolarité ici.")["reussi"]
    faux = juger_reponse(q, "Je n'ai pas la durée officielle de cette formation ici.")
    assert not faux["reussi"] and not faux["sujet_ok"]
