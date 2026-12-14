"""Tests de la vérification de fraîcheur des tarifs (architecture révision 3, §7.5).

Aucun accès à internet : la page officielle est simulée avec httpx.MockTransport.
"""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.services import chat_service
from app.services import fraicheur_service as fs

MAINTENANT = datetime(2026, 12, 14, tzinfo=timezone.utc)
URL = "https://iit.tn/licences/"


@pytest.fixture(autouse=True)
def cache_vide():
    fs.vider_cache()
    yield
    fs.vider_cache()


def formation(date_collecte=MAINTENANT - timedelta(days=60), url=URL):
    return SimpleNamespace(id=7, nom="Licence en Informatique", source_url=url, date_collecte=date_collecte)


def client_page(html, statut=200, appels=None):
    def repondre(requete):
        if appels is not None:
            appels.append(str(requete.url))
        return httpx.Response(statut, text=html)
    return httpx.Client(transport=httpx.MockTransport(repondre))


# ----------------------------------------------------------------------------- règles

@pytest.mark.parametrize("url, attendu", [
    ("https://iit.tn/licences/", True),
    ("https://www.isb.tn/programme-lba/", True),
    ("http://iit.tn/licences/", False),              # pas https
    ("https://iit.tn.pirate.com/", False),           # faux domaine
    ("https://exemple.com/iit.tn", False),
    (None, False),
])
def test_liste_blanche_des_domaines(url, attendu):
    assert fs.est_url_officielle(url, ["iit.tn", "isb.tn", "isa.tn"]) is attendu


def test_source_ancienne():
    assert fs.source_ancienne(MAINTENANT - timedelta(days=31), MAINTENANT, jours=30)
    assert not fs.source_ancienne(MAINTENANT - timedelta(days=5), MAINTENANT, jours=30)
    assert fs.source_ancienne(None, MAINTENANT, jours=30)      # date inconnue : à vérifier


@pytest.mark.parametrize("texte, montants", [
    ("Frais : 5800DT/2900€", [Decimal("5800")]),
    ("Scolarité 4 800 TND par an", [Decimal("4800")]),
    ("Montant : 4.800 dinars", [Decimal("4800")]),
    ("1er versement 1600,500 DT", [Decimal("1600.500")]),
    ("Promotion 2026, 3 ans d'études", []),                     # pas de devise : pas un montant
])
def test_extraire_montants(texte, montants):
    assert fs.extraire_montants(texte) == montants


def test_texte_de_la_page_ignore_scripts_et_balises():
    html = "<html><script>var prix='9999 DT'</script><p>Frais&nbsp;: <b>5800 DT</b></p></html>"
    assert fs.extraire_montants(fs.texte_de_la_page(html)) == [Decimal("5800")]


def test_comparer_montant():
    assert fs.comparer_montant(Decimal("4800"), [Decimal("4800.00")]) == (fs.CONCORDANT, Decimal("4800.00"))
    assert fs.comparer_montant(Decimal("4800"), [Decimal("5200"), Decimal("300")]) == (fs.DIVERGENT, Decimal("5200"))
    assert fs.comparer_montant(Decimal("4800"), []) == (fs.IMPOSSIBLE, None)


# ----------------------------------------------------------------------------- vérification

def test_concordant():
    r = fs.verifier_tarif(formation(), Decimal("4800"), http_client=client_page("<p>4800 DT</p>"),
                          maintenant=MAINTENANT)
    assert r.statut == fs.CONCORDANT and r.valeur_site == "4800.00 TND"


def test_divergent():
    r = fs.verifier_tarif(formation(), Decimal("4800"), http_client=client_page("<p>Frais : 5 200 DT</p>"),
                          maintenant=MAINTENANT)
    assert r.statut == fs.DIVERGENT
    assert r.valeur_reference == "4800.00 TND" and r.valeur_site == "5200.00 TND"
    assert "sources divergentes" in fs.consigne_verification([r])


def test_page_sans_montant_n_est_pas_une_divergence():
    r = fs.verifier_tarif(formation(), Decimal("4800"), http_client=client_page("<p>Bienvenue</p>"),
                          maintenant=MAINTENANT)
    assert r.statut == fs.IMPOSSIBLE


def test_site_injoignable():
    r = fs.verifier_tarif(formation(), Decimal("4800"), http_client=client_page("", statut=503),
                          maintenant=MAINTENANT)
    assert r.statut == fs.INJOIGNABLE
    assert "n'a pas pu être revérifié" in fs.consigne_verification([r])


def test_donnee_recente_pas_de_verification():
    appels = []
    r = fs.verifier_tarif(formation(date_collecte=MAINTENANT - timedelta(days=3)), Decimal("4800"),
                          http_client=client_page("<p>4800 DT</p>", appels=appels), maintenant=MAINTENANT)
    assert r is None and appels == []


def test_url_non_officielle_jamais_lue():
    appels = []
    r = fs.verifier_tarif(formation(url="https://exemple.com/faux"), Decimal("4800"),
                          http_client=client_page("<p>4800 DT</p>", appels=appels), maintenant=MAINTENANT)
    assert r is None and appels == []


def test_cache_une_lecture_par_page():
    appels = []
    client = client_page("<p>4800 DT</p>", appels=appels)
    for _ in range(3):
        fs.verifier_tarif(formation(), Decimal("4800"), http_client=client, maintenant=MAINTENANT)
    assert appels == [URL]


# ----------------------------------------------------------------------------- intégration au chat

def test_chat_verifie_les_tarifs_renvoyes_par_l_outil(monkeypatch):
    journal = []
    bloc_outil = json.dumps({
        "outil": "consulter_tarifs",
        "donnees": {"formation": {"id": 7, "nom": "Licence en Informatique"},
                    "tarifs": [{"frais_scolarite": 4800.0, "devise": "TND"}]},
        "sources": [],
    })
    db = SimpleNamespace(get=lambda modele, id_: formation() if id_ == 7 else None)
    monkeypatch.setattr(chat_service, "journaliser", lambda db, **kw: journal.append(kw))
    monkeypatch.setattr(chat_service.fraicheur_service, "lire_page",
                        lambda url, **kw: "Frais : 5200 DT")

    bloc, consigne = chat_service.verifier_fraicheur_tarifs(
        db, SimpleNamespace(id=1, utilisateur_id=None), bloc_outil)

    verification = json.loads(bloc)
    assert verification["outil"] == "verification_site_officiel"
    assert verification["donnees"][0]["statut"] == "divergent"
    assert "5200.00 TND" in consigne and "4800.00 TND" in consigne
    assert journal[0]["evenement"] == "verification_fraicheur" and journal[0]["statut"] == "divergent"


def test_chat_sans_tarif_rien_a_verifier():
    bloc_outil = json.dumps({"outil": "lister_formations", "donnees": {"formations": []}})
    assert chat_service.verifier_fraicheur_tarifs(None, None, bloc_outil) == (None, "")
    assert chat_service.verifier_fraicheur_tarifs(None, None, None) == (None, "")