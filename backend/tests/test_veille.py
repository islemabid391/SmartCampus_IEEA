"""Tests de la veille des sites officiels (architecture révision 3, §12.5).

Aucun accès à internet : les pages officielles sont simulées avec httpx.MockTransport.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalogue import Etablissement, Formation, Tarif
from app.models.journal_action import JournalAction
from app.models.veille import VeillePage
from app.services import veille_service as vs
from app.services.veille_worker import passage_unique

from tests.test_recherche import iit  # noqa: F401  (un responsable de l'IIT)

URL = "https://iit.tn/veille-test-licence/"
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def formation_surveillee(db_session):
    etab = Etablissement(code="TVEI", nom="Établissement test veille")
    db_session.add(etab)
    db_session.flush()
    formation = Formation(etablissement_id=etab.id, code="TVEI-LIC", nom="Licence test veille",
                          cycle="licence", duree_annees=3, statut_publication="publie", source_url=URL)
    db_session.add(formation)
    db_session.flush()
    db_session.add(Tarif(formation_id=formation.id, frais_scolarite=Decimal("4800"), devise="TND",
                         statut_publication="publie"))
    db_session.flush()
    return formation


def client_http(pages: dict[str, tuple[int, str]]):
    """pages : url -> (statut HTTP, html). Une URL absente répond 404."""
    def repondre(requete):
        statut, html = pages.get(str(requete.url), (404, ""))
        return httpx.Response(statut, text=html)
    return httpx.Client(transport=httpx.MockTransport(repondre))


def verifier(db, pages, quand=T0):
    bilan = vs.BilanVeille()
    statut = vs.verifier_page(db, URL, client_http(pages), quand, bilan)
    return statut, bilan


def page(db):
    return db.scalar(select(VeillePage).where(VeillePage.url == URL))


def evenements(db, nom):
    return db.scalars(select(JournalAction).where(JournalAction.evenement == nom)).all()


# ----------------------------------------------------------------------------- une page

def test_premiere_visite_enregistre_la_page(db_session, formation_surveillee):
    statut, bilan = verifier(db_session, {URL: (200, "<p>Frais : 4800 DT</p>")})
    assert statut == vs.NOUVELLE and bilan.divergences == []
    suivi = page(db_session)
    assert suivi.empreinte and suivi.montants == ["4800"] and suivi.echecs_consecutifs == 0


def test_page_inchangee(db_session, formation_surveillee):
    verifier(db_session, {URL: (200, "<p>Frais : 4800 DT</p>")})
    statut, _ = verifier(db_session, {URL: (200, "<p>Frais : 4800 DT</p>")}, T0 + timedelta(days=1))
    assert statut == vs.INCHANGEE
    assert page(db_session).dernier_changement == T0                 # pas de changement noté


def test_page_modifiee_avec_nouveau_tarif_signale_une_divergence(db_session, formation_surveillee):
    verifier(db_session, {URL: (200, "<p>Frais : 4800 DT</p>")})
    statut, bilan = verifier(db_session, {URL: (200, "<p>Frais : 5200 DT</p>")}, T0 + timedelta(days=1))

    assert statut == vs.MODIFIEE
    assert bilan.divergences == [{
        "formation_id": formation_surveillee.id, "formation": "Licence test veille",
        "tarif_id": bilan.divergences[0]["tarif_id"],
        "valeur_base": "4800.00 TND", "valeur_site": "5200.00 TND", "url": URL,
    }]
    assert evenements(db_session, "veille_divergence")[-1].details["valeur_site"] == "5200.00 TND"
    # Le catalogue n'est jamais modifié automatiquement : le responsable valide.
    tarif = db_session.scalar(select(Tarif).where(Tarif.formation_id == formation_surveillee.id))
    assert tarif.frais_scolarite == Decimal("4800")


def test_page_modifiee_sans_changement_de_tarif(db_session, formation_surveillee):
    verifier(db_session, {URL: (200, "<p>Frais : 4800 DT</p>")})
    statut, bilan = verifier(db_session, {URL: (200, "<p>Frais : 4800 DT. Nouveau : stage.</p>")},
                             T0 + timedelta(days=1))
    assert statut == vs.MODIFIEE and bilan.divergences == []


def test_page_inaccessible_alerte_apres_trois_echecs(db_session, formation_surveillee):
    for jour in range(3):
        statut, bilan = verifier(db_session, {URL: (503, "")}, T0 + timedelta(days=jour))
    assert statut == vs.INACCESSIBLE and page(db_session).echecs_consecutifs == 3
    assert bilan.alertes == [URL]
    assert evenements(db_session, "veille_alerte")[-1].details["url"] == URL
    # La page revient : le compteur repart à zéro.
    verifier(db_session, {URL: (200, "<p>4800 DT</p>")}, T0 + timedelta(days=4))
    assert page(db_session).echecs_consecutifs == 0


def test_seules_les_url_officielles_sont_surveillees(db_session, formation_surveillee):
    formation_surveillee.source_url = "https://exemple.com/faux"
    db_session.flush()
    assert URL not in vs.urls_a_surveiller(db_session)
    assert "https://exemple.com/faux" not in vs.urls_a_surveiller(db_session)


# ----------------------------------------------------------------------------- passage complet

def test_lancer_veille_bilan_et_journal(db_session, formation_surveillee, monkeypatch):
    monkeypatch.setattr(vs, "urls_a_surveiller", lambda db: [URL])
    bilan = vs.lancer_veille(db_session, http_client=client_http({URL: (200, "<p>5200 DT</p>")}),
                             maintenant=T0, delai_s=0)
    assert bilan.pages == 1 and bilan.nouvelles == 1 and len(bilan.divergences) == 1
    passage = evenements(db_session, "veille_passage")[-1]
    assert passage.details["pages"] == 1 and passage.details["divergences"] == 1


def test_passage_automatique_ne_leve_jamais(monkeypatch):
    def en_panne():
        raise RuntimeError("base indisponible")
    assert passage_unique(session_factory=en_panne) is False


# ----------------------------------------------------------------------------- API

def test_api_lancer_et_lire(client, db_session, iit, formation_surveillee, monkeypatch):  # noqa: F811
    monkeypatch.setattr(vs, "urls_a_surveiller", lambda db: [URL])
    faux_client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="4800 DT")))
    monkeypatch.setattr(vs.httpx, "Client", lambda **kw: faux_client)
    monkeypatch.setattr(vs.settings, "veille_delai_requetes_s", 0)
    entete = {"Authorization": f"Bearer {create_access_token(iit.id, iit.role)}"}

    assert client.post("/api/v1/agent/veille/lancer").status_code == 401
    reponse = client.post("/api/v1/agent/veille/lancer", headers=entete)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["pages"] == 1 and reponse.json()["divergences"] == []

    pages = client.get("/api/v1/agent/veille", headers=entete).json()
    assert [p["url"] for p in pages if p["url"] == URL] == [URL]