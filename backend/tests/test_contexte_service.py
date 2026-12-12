"""Contexte officiel envoyé au LLM (catalogue IIT / ISB / ISA)."""

from app.models.catalogue import Etablissement, Formation
from app.services.contexte_service import _mots_cles, construire_contexte_officiel


def _catalogue(db):
    iit = Etablissement(code="TIIT", nom="Institut test")
    isa = Etablissement(code="TISA", nom="Ecole test d'architecture")
    db.add_all([iit, isa])
    db.flush()
    db.add_all([
        Formation(etablissement_id=iit.id, code="T-INFO", nom="Licence test en informatique",
                  cycle="licence", duree_annees=3, statut_publication="publie",
                  description="Programmation et réseaux."),
        Formation(etablissement_id=isa.id, code="T-ARCHI", nom="Cursus test en architecture",
                  cycle="autre", duree_annees=6, statut_publication="publie"),
        Formation(etablissement_id=iit.id, code="T-BROUILLON", nom="Formation test en brouillon",
                  cycle="licence", duree_annees=3, statut_publication="brouillon"),
    ])
    db.flush()


def test_mots_cles_comprend_synonymes_et_arabizi():
    assert "informatique" in _mots_cles("nheb nakra info")
    assert "architecture" in _mots_cles("Je veux faire archi")


def test_liste_complete_et_details_de_la_bonne_formation(db_session):
    _catalogue(db_session)
    contexte = construire_contexte_officiel(db_session, "je veux étudier l'informatique à TIIT")

    liste, details = contexte.split("## Détails")
    assert "Licence test en informatique" in liste
    assert "Cursus test en architecture" in liste
    assert "Formation test en brouillon" not in contexte  # non publiée
    assert "Licence test en informatique (TIIT)" in details
    assert "Cursus test en architecture" not in details


def test_question_de_suivi_utilise_les_messages_precedents(db_session):
    _catalogue(db_session)
    contexte = construire_contexte_officiel(
        db_session, "et ça dure combien ?", ["je m'intéresse à l'architecture"]
    )
    assert "Cursus test en architecture (TISA)" in contexte.split("## Détails")[1]

def test_etablissement_cite_en_tunisien(db_session):
    _catalogue(db_session)
    contexte = construire_contexte_officiel(db_session, "chnowa fama fil TISA ?")
    details = contexte.split("## Détails")[1]
    assert "Cursus test en architecture (TISA)" in details
    assert "Licence test en informatique" not in details


def test_frais_absents_ecrits_clairement(db_session):
    _catalogue(db_session)
    contexte = construire_contexte_officiel(db_session, "combien coûte l'architecture ?")
    assert "Frais de scolarité : NON DISPONIBLES" in contexte    