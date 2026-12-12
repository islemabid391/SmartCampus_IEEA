"""Tests SA-45 : découpage en passages, embeddings et informations de source.

Le modèle d'embedding n'est jamais appelé pour de vrai : un faux serveur (httpx.MockTransport)
répond comme l'API /v1/embeddings d'Ollama.
"""
import hashlib
import io
import json
import math

import httpx
import pytest

from app.core.config import settings
from app.services import embedding_service
from app.services.decoupage_service import ConfigDecoupage, decouper_document
from app.services.embedding_service import EmbeddingError, generer_embeddings
from app.services.extraction import DocumentExtrait, Section, StatutExtraction

PHRASE = "Les candidats titulaires d'un baccalauréat scientifique peuvent déposer leur dossier en ligne. "


def _doc(*sections: Section) -> DocumentExtrait:
    return DocumentExtrait(nom_fichier="test.pdf", format="pdf", statut=StatutExtraction.OK,
                           sections=list(sections))


def _section(chemin, texte, debut=1, fin=None) -> Section:
    return Section(titre=chemin[-1] if chemin else None, niveau=len(chemin), chemin=list(chemin),
                   texte=texte, page_debut=debut, page_fin=fin or debut)


def _faux_serveur(appels=None, dimension=None, statuts=None):
    """Faux /v1/embeddings : vecteur déterministe par texte (non normalisé exprès)."""
    statuts = list(statuts or [])

    def repondre(requete: httpx.Request) -> httpx.Response:
        corps = json.loads(requete.content)
        if appels is not None:
            appels.append(corps)
        if statuts:
            return httpx.Response(statuts.pop(0))
        dim = dimension or settings.embedding_dimension
        donnees = []
        for i, texte in enumerate(corps["input"]):
            graine = hashlib.sha256(texte.encode()).digest()
            donnees.append({"index": i, "embedding": [graine[j % 32] + 1.0 for j in range(dim)]})
        donnees.reverse()                                 # l'ordre doit venir de "index"
        return httpx.Response(200, json={"data": donnees, "model": corps["model"]})

    return httpx.Client(transport=httpx.MockTransport(repondre))


# ----------------------------------------------------------------------------- découpage

def test_document_vide_donne_aucun_passage():
    assert decouper_document(_doc()) == []
    assert decouper_document(_doc(_section(["Titre"], "   "))) == []


def test_taille_max_respectee_et_aucun_texte_perdu():
    cfg = ConfigDecoupage()
    phrases = [f"Phrase numéro {i} sur les frais de scolarité du cycle préparatoire." for i in range(120)]
    paragraphes = ["".join(p + " " for p in phrases[i:i + 6]).strip() for i in range(0, 120, 6)]
    passages = decouper_document(_doc(_section(["Frais"], "\n\n".join(paragraphes))), cfg)
    assert len(passages) > 3
    assert all(p.nb_caracteres <= cfg.taille_max for p in passages)
    tout = " ".join(p.texte for p in passages)
    for phrase in phrases:                                 # aucune phrase perdue ni coupée
        assert phrase in tout
    assert [p.ordre for p in passages] == list(range(len(passages)))


def test_chevauchement_entre_passages_voisins():
    phrases = [f"Information importante numéro {i} pour les candidats." for i in range(80)]
    texte = "\n\n".join(" ".join(phrases[i:i + 3]) for i in range(0, 80, 3))
    passages = decouper_document(_doc(_section(["Admission"], texte)))
    assert len(passages) >= 2
    for avant, apres in zip(passages, passages[1:]):
        derniere_phrase = avant.texte.split("\n\n")[-1].split(". ")[-1]
        assert derniere_phrase in apres.texte              # la fin du précédent est reprise


def test_paragraphe_geant_coupe_entre_phrases_puis_entre_mots():
    cfg = ConfigDecoupage()
    long = PHRASE * 40                                     # un seul paragraphe de ~3800 caractères
    sans_point = "mot " * 600                              # une « phrase » sans ponctuation
    for texte in (long, sans_point):
        passages = decouper_document(_doc(_section(["Annexe"], texte)), cfg)
        assert len(passages) > 1
        assert all(p.nb_caracteres <= cfg.taille_max for p in passages)
    for p in decouper_document(_doc(_section(["Annexe"], long)), cfg):
        assert p.texte.endswith(".")                       # jamais coupé au milieu d'une phrase


def test_pas_de_melange_entre_grandes_parties():
    passages = decouper_document(_doc(
        _section(["Admission"], PHRASE * 4, 1),
        _section(["Tarifs"], "Frais : 5800 TND par an. " * 20, 2),
    ))
    for p in passages:
        assert not ("baccalauréat" in p.texte and "TND" in p.texte)
    assert {tuple(p.chemin) for p in passages} == {("Admission",), ("Tarifs",)}


def test_petite_section_collee_a_la_suivante_avec_son_titre():
    passages = decouper_document(_doc(
        _section(["Admission", "Calendrier"], "Dépôt avant le 15 juillet.", 2),
        _section(["Admission", "Dossier"], PHRASE * 5, 3),
    ))
    assert len(passages) == 1
    p = passages[0]
    assert p.texte.startswith("Calendrier\nDépôt avant le 15 juillet.")   # le titre n'est pas perdu
    assert p.chemin == ["Admission", "Dossier"]
    assert (p.page_debut, p.page_fin) == (2, 3)


def test_petite_section_seule_si_la_suivante_est_une_autre_partie():
    passages = decouper_document(_doc(
        _section(["Admission"], "Dépôt avant le 15 juillet.", 1),
        _section(["Tarifs"], "Frais : 5800 TND par an. " * 20, 2),
    ))
    assert passages[0].texte == "Dépôt avant le 15 juillet."
    assert passages[0].chemin == ["Admission"]


def test_doublons_supprimes():
    passages = decouper_document(_doc(
        _section(["Bienvenue à l'IIT"], "Bienvenue à l'IIT", 1),
        _section(["Autre"], "Bienvenue  à l'IIT", 1),
    ))
    assert len(passages) == 1


def test_source_et_texte_a_vectoriser():
    passages = decouper_document(_doc(_section(["Admission", "Licence"], PHRASE * 5, 2, 3)))
    p = passages[0]
    assert (p.page_debut, p.page_fin) == (2, 3)
    a_vectoriser = p.texte_a_vectoriser("Brochure IIT")
    assert a_vectoriser.startswith("Brochure IIT\nAdmission > Licence\n")
    assert a_vectoriser.endswith(p.texte)


# ----------------------------------------------------------------------------- embeddings

def test_embeddings_par_lots_dans_l_ordre_et_normalises(monkeypatch):
    monkeypatch.setattr(settings, "embedding_taille_lot", 3)
    appels: list[dict] = []
    textes = [f"texte {i}" for i in range(7)]
    vecteurs = generer_embeddings(textes, _faux_serveur(appels))
    assert [len(a["input"]) for a in appels] == [3, 3, 1]
    assert all(a["model"] == settings.embedding_model for a in appels)
    assert len(vecteurs) == 7 and all(len(v) == settings.embedding_dimension for v in vecteurs)
    assert all(math.isclose(sum(x * x for x in v), 1.0, rel_tol=1e-9) for v in vecteurs)
    seul = generer_embeddings(["texte 5"], _faux_serveur())
    assert seul[0] == vecteurs[5]                          # même texte → même vecteur, à la bonne place


def test_liste_vide_sans_appel():
    appels: list[dict] = []
    assert generer_embeddings([], _faux_serveur(appels)) == [] and appels == []


def test_mauvaise_dimension_refusee():
    with pytest.raises(EmbeddingError, match="Dimension"):
        generer_embeddings(["a"], _faux_serveur(dimension=768))


def test_nouvelle_tentative_puis_succes(monkeypatch):
    monkeypatch.setattr(embedding_service.time, "sleep", lambda s: None)
    appels: list[dict] = []
    assert len(generer_embeddings(["a"], _faux_serveur(appels, statuts=[503]))) == 1
    assert len(appels) == 2


def test_erreurs_claires(monkeypatch):
    monkeypatch.setattr(embedding_service.time, "sleep", lambda s: None)
    with pytest.raises(EmbeddingError, match="ollama pull"):
        generer_embeddings(["a"], _faux_serveur(statuts=[404]))
    with pytest.raises(EmbeddingError, match="indisponible"):
        generer_embeddings(["a"], _faux_serveur(statuts=[500, 500, 500]))

    def injoignable(requete):
        raise httpx.ConnectError("refus", request=requete)
    with pytest.raises(EmbeddingError, match="injoignable"):
        generer_embeddings(["a"], httpx.Client(transport=httpx.MockTransport(injoignable)))


# ----------------------------------------------------------------------------- en base (SA-41/42)

@pytest.fixture
def version_importee(db_session, tmp_path, monkeypatch):
    from fastapi import UploadFile
    from sqlalchemy import select

    from app.models.catalogue import Etablissement
    from app.models.utilisateur import Utilisateur
    from app.services import document_service

    monkeypatch.setattr(settings, "documents_dossier", str(tmp_path / "documents"))
    iit = db_session.scalar(select(Etablissement).where(Etablissement.code == "IIT"))
    responsable = Utilisateur(email="sa45@example.com", mot_de_passe_hash="x", role="responsable",
                              nom="Test", prenom="SA45", etablissement_id=iit.id)
    db_session.add(responsable)
    db_session.flush()
    contenu = ("Admission\n\n" + PHRASE * 8 + "\n\nFrais de scolarité\n\n"
               + "Cycle préparatoire : 5800 TND par an. " * 25).encode()
    document = document_service.creer_document(
        db_session, responsable, UploadFile(file=io.BytesIO(contenu), filename="brochure.txt"),
        "Brochure IIT", "brochure")
    return document_service.version_courante(db_session, document)


def test_passages_enregistres_avec_embedding_et_source(db_session, version_importee):
    from app.models.document import ChunkDocument
    from app.services.passage_service import generer_passages_version, passages_avec_source

    r = generer_passages_version(db_session, version_importee, http_client=_faux_serveur())
    assert r.reussi and r.nb_passages >= 2 and r.modele == settings.embedding_model

    resultats = passages_avec_source(db_session, version_importee.id)
    assert len(resultats) == r.nb_passages
    for chunk, source in resultats:
        assert len(chunk.embedding) == settings.embedding_dimension
        assert chunk.modele_embedding == settings.embedding_model
        assert chunk.nb_caracteres == len(chunk.texte)
        assert source["document_id"] == version_importee.document_id
        assert source["nom_fichier"] == "brochure.txt" and source["numero_version"] == 1
        assert source["citation"].startswith("Brochure IIT (brochure.txt, version 1)")
    assert any("5800 TND" in c.texte for c, _ in resultats)

    # relancer remplace les passages (pas de doublons, pas d'erreur d'unicité)
    r2 = generer_passages_version(db_session, version_importee, http_client=_faux_serveur())
    assert r2.reussi
    total = db_session.query(ChunkDocument).filter_by(version_id=version_importee.id).count()
    assert total == r2.nb_passages


def test_panne_du_modele_garde_les_anciens_passages(db_session, version_importee, monkeypatch):
    from app.services.passage_service import generer_passages_version, passages_avec_source

    monkeypatch.setattr(embedding_service.time, "sleep", lambda s: None)
    assert generer_passages_version(db_session, version_importee, http_client=_faux_serveur()).reussi
    avant = [c.texte for c, _ in passages_avec_source(db_session, version_importee.id)]

    r = generer_passages_version(db_session, version_importee, http_client=_faux_serveur(statuts=[503] * 3))
    assert not r.reussi and any("indisponible" in m for m in r.messages)
    assert [c.texte for c, _ in passages_avec_source(db_session, version_importee.id)] == avant


def test_fichier_absent_echec_sans_exception(db_session, version_importee):
    from app.services.passage_service import generer_passages_version

    version_importee.url_fichier = "999/absent.pdf"
    r = generer_passages_version(db_session, version_importee, http_client=_faux_serveur())
    assert not r.reussi and r.nb_passages == 0


def test_derniere_petite_section_collee_a_la_precedente():
    passages = decouper_document(_doc(
        _section(["Projet", "Objectifs"], PHRASE * 5, 3),
        _section(["Projet", "Bon travail"], "Bon travail à tous", 4),
    ))
    assert len(passages) == 1
    assert passages[0].texte.endswith("Bon travail\nBon travail à tous")
    assert (passages[0].page_debut, passages[0].page_fin) == (3, 4)

def test_fragments_minuscules_ecartes_sauf_chiffres_ou_seuls():
    """SA-58 : « Master » (page de garde) est du bruit ; « Frais : 5800 » est un fait."""
    passages = decouper_document(_doc(
        _section(["Garde"], "Master", 1),
        _section(["Frais"], "Frais : 5800", 2),
        _section(["Admission"], PHRASE * 5, 3),
    ))
    textes = [p.texte for p in passages]
    assert "Master" not in textes and "Frais : 5800" in textes
    seul = decouper_document(_doc(_section(["Garde"], "Master", 1)))
    assert [p.texte for p in seul] == ["Master"]
