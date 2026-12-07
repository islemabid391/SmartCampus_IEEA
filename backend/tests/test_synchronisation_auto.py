"""Tests SA-49 : traitement automatique, suivi d'état, reprise des tâches bloquées."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models.document import ChunkDocument, TacheSynchronisation
from app.services import document_service, indexation_service, sync_worker
from app.services.indexation_service import reclamer_tache
from app.services.synchronisation_service import compter_par_statut, recuperer_taches_bloquees

from tests.test_recherche import (  # noqa: F401  (fixtures et helpers partagés)
    FRAIS, _doc, file_de_taches_vide, iit, sans_vrai_modele)


def _fabrique(db):
    """Session de test réutilisée sans être fermée (elle porte la transaction du test)."""
    @contextmanager
    def ouvrir():
        yield db
    return ouvrir


def _nb_chunks(db, document):
    return db.scalar(select(func.count()).select_from(ChunkDocument).where(
        ChunkDocument.version_id == document_service.version_courante(db, document).id))


def _tache(db, document):
    return db.scalar(select(TacheSynchronisation).where(
        TacheSynchronisation.document_id == document.id).order_by(TacheSynchronisation.id.desc()))


def test_passage_unique_indexe_un_ajout(db_session, iit):
    document = _doc(db_session, iit, FRAIS, "Frais")
    assert _tache(db_session, document).statut == "en_attente"

    assert sync_worker.passage_unique(_fabrique(db_session)) == 1

    tache = _tache(db_session, document)
    assert tache.statut == "termine" and tache.nb_chunks > 0 and tache.date_fin is not None
    assert _nb_chunks(db_session, document) == tache.nb_chunks


def test_passage_unique_suppression_et_file_vide(db_session, iit):
    document = _doc(db_session, iit, FRAIS, "Frais")
    sync_worker.passage_unique(_fabrique(db_session))
    assert _nb_chunks(db_session, document) > 0
    document_service.retirer_document(db_session, document)

    assert sync_worker.passage_unique(_fabrique(db_session)) == 1
    assert _tache(db_session, document).type_operation == "suppression"
    assert _nb_chunks(db_session, document) == 0
    assert sync_worker.passage_unique(_fabrique(db_session)) == 0        # plus rien à faire


def test_suivi_des_etats(db_session, iit, monkeypatch):
    _doc(db_session, iit, FRAIS, "A")
    assert compter_par_statut(db_session)["en_attente"] == 1

    monkeypatch.setattr(indexation_service, "generer_passages_version",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boum")))
    sync_worker.passage_unique(_fabrique(db_session))
    compte = compter_par_statut(db_session)
    assert compte["echec"] == 1 and compte["en_attente"] == 0


def test_reclamation_atomique_une_seule_fois(db_session, iit):
    document = _doc(db_session, iit, FRAIS, "Frais")
    tache = _tache(db_session, document)

    premiere = reclamer_tache(db_session, tache.id)
    assert premiere is not None and premiere.statut == "en_cours" and premiere.nb_tentatives == 1
    assert reclamer_tache(db_session, tache.id) is None                  # déjà prise


def test_tache_bloquee_reprise(db_session, iit):
    document = _doc(db_session, iit, FRAIS, "Frais")
    tache = _tache(db_session, document)
    reclamer_tache(db_session, tache.id)

    assert recuperer_taches_bloquees(db_session) == 0                    # récente : on n'y touche pas
    tache.date_debut = datetime.now(timezone.utc) - timedelta(seconds=settings.sync_delai_blocage_secondes + 5)
    db_session.flush()
    assert recuperer_taches_bloquees(db_session) == 1
    db_session.refresh(tache)
    assert tache.statut == "echec" and "interrompu" in tache.message_erreur

    sync_worker.passage_unique(_fabrique(db_session))                    # retentée automatiquement
    db_session.refresh(tache)
    assert tache.statut == "termine" and tache.nb_tentatives == 2


def test_passage_unique_ne_leve_jamais(monkeypatch):
    def casse():
        raise RuntimeError("base injoignable")
    assert sync_worker.passage_unique(casse) == 0


def test_worker_demarre_et_s_arrete(monkeypatch):
    appels = []
    monkeypatch.setattr(sync_worker, "passage_unique", lambda *a, **k: appels.append(1) or 0)
    monkeypatch.setattr(settings, "sync_intervalle_secondes", 0.01)
    w = sync_worker.SyncWorker()
    w.demarrer()
    assert w.actif
    w._stop.wait(0.1)
    w.arreter()
    assert not w.actif and appels


def test_api_etat_et_taches(client, db_session, iit):
    document = _doc(db_session, iit, FRAIS, "Frais")
    entete = {"Authorization": f"Bearer {create_access_token(iit.id, iit.role)}"}

    etat = client.get("/api/v1/synchronisation/etat", headers=entete)
    assert etat.status_code == 200
    assert etat.json()["en_attente"] == 1 and etat.json()["worker_actif"] is False

    taches = client.get("/api/v1/synchronisation/taches?statut=en_attente", headers=entete).json()
    assert [t["document_id"] for t in taches] == [document.id]
    assert client.get("/api/v1/synchronisation/taches?statut=nimporte", headers=entete).status_code == 422


def test_api_reservee_aux_responsables(client):
    assert client.get("/api/v1/synchronisation/etat").status_code in (401, 403)
