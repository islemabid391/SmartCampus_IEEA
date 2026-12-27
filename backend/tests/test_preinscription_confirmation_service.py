from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import pytest

from app.core.roles import Role
from app.models.catalogue import Etablissement, Formation
from app.models.confirmation_preinscription import ConfirmationPreinscription
from app.models.utilisateur import Conversation, Preinscription, Utilisateur
from app.services import preinscription_confirmation_service as service
from app.services.preinscription_confirmation_service import PreinscriptionErreur


@pytest.fixture
def donnees_preinscription(db_session):
    suffixe = uuid4().hex[:12]

    etablissement = Etablissement(
        code=f"TEST-{suffixe}",
        nom="Établissement de test",
    )
    db_session.add(etablissement)
    db_session.flush()

    candidat = Utilisateur(
        email=f"candidat-{suffixe}@test.local",
        mot_de_passe_hash="hash-test",
        role=Role.CANDIDAT,
        nom="Test",
        prenom="Candidat",
        actif=True,
    )
    db_session.add(candidat)
    db_session.flush()

    conversation = Conversation(utilisateur_id=candidat.id)
    db_session.add(conversation)
    db_session.flush()

    formation = Formation(
        etablissement_id=etablissement.id,
        code=f"FORM-{suffixe}",
        nom="Formation de test",
        cycle="ingenieur",
        duree_annees=3,
        statut_publication="publie",
    )
    db_session.add(formation)
    db_session.flush()

    return {
        "db": db_session,
        "candidat": candidat,
        "conversation": conversation,
        "formation": formation,
    }


def test_demander_confirmation_cree_une_demande_sans_preinscription(
    donnees_preinscription,
):
    data = donnees_preinscription

    resultat = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    assert resultat["statut"] == "confirmation_requise"
    assert resultat["token"]
    assert resultat["formation"] == data["formation"].nom

    preinscription = data["db"].query(Preinscription).filter_by(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
    ).first()

    assert preinscription is None

    demande = data["db"].query(ConfirmationPreinscription).filter_by(
        id=resultat["confirmation_id"]
    ).one()

    assert demande.token_hash == sha256(
        resultat["token"].encode("utf-8")
    ).hexdigest()
    assert demande.token_hash != resultat["token"]
    assert demande.date_consommation is None


def test_confirmer_cree_un_brouillon_apres_consentement(
    donnees_preinscription,
):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    resultat = service.confirmer_preinscription(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
        True,
    )

    assert resultat["statut"] == "brouillon"
    assert "pas encore été soumise officiellement" in resultat["message"]

    preinscription = data["db"].query(Preinscription).filter_by(
        id=resultat["preinscription_id"]
    ).one()

    assert preinscription.utilisateur_id == data["candidat"].id
    assert preinscription.formation_id == data["formation"].id
    assert preinscription.statut == "brouillon"
    assert preinscription.consentement is True

    confirmation = data["db"].query(ConfirmationPreinscription).filter_by(
        token_hash=sha256(demande["token"].encode("utf-8")).hexdigest()
    ).one()

    assert confirmation.date_consommation is not None


def test_refuser_confirmation_sans_consentement(donnees_preinscription):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.confirmer_preinscription(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            demande["token"],
            False,
        )

    assert erreur.value.status_code == 400
    assert "consentement explicite" in erreur.value.message

    assert data["db"].query(Preinscription).filter_by(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
    ).count() == 0


def test_refuser_jeton_inconnu(donnees_preinscription):
    data = donnees_preinscription

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.confirmer_preinscription(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            "jeton-inconnu-" + ("x" * 30),
            True,
        )

    assert erreur.value.status_code == 404
    assert data["db"].query(Preinscription).filter_by(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
    ).count() == 0


def test_refuser_jeton_expire(donnees_preinscription):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    confirmation = data["db"].query(ConfirmationPreinscription).filter_by(
        id=demande["confirmation_id"]
    ).one()

    confirmation.date_expiration = datetime.now(timezone.utc) - timedelta(minutes=1)
    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.confirmer_preinscription(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            demande["token"],
            True,
        )

    assert erreur.value.status_code == 410
    assert data["db"].query(Preinscription).filter_by(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
    ).count() == 0


def test_reutilisation_jeton_retourne_le_meme_brouillon(
    donnees_preinscription,
):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    premier_resultat = service.confirmer_preinscription(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
        True,
    )

    deuxieme_resultat = service.confirmer_preinscription(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
        True,
    )

    assert premier_resultat["preinscription_id"] == (
        deuxieme_resultat["preinscription_id"]
    )
    assert premier_resultat == deuxieme_resultat

    assert data["db"].query(Preinscription).filter_by(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
    ).count() == 1

    confirmation = data["db"].query(
        ConfirmationPreinscription
    ).filter_by(id=demande["confirmation_id"]).one()

    assert confirmation.preinscription_id == (
        premier_resultat["preinscription_id"]
    )
    assert confirmation.date_consommation is not None


def test_refuser_conversation_appartenant_a_un_autre_candidat(
    donnees_preinscription,
):
    data = donnees_preinscription
    suffixe = uuid4().hex[:12]

    autre_candidat = Utilisateur(
        email=f"autre-{suffixe}@test.local",
        mot_de_passe_hash="hash-test",
        role=Role.CANDIDAT,
        nom="Autre",
        prenom="Candidat",
        actif=True,
    )
    data["db"].add(autre_candidat)
    data["db"].flush()

    autre_conversation = Conversation(utilisateur_id=autre_candidat.id)
    data["db"].add(autre_conversation)
    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            autre_conversation.id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 404


def test_refuser_candidat_inactif(donnees_preinscription):
    data = donnees_preinscription
    data["candidat"].actif = False
    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 403


def test_refuser_formation_non_publiee(donnees_preinscription):
    data = donnees_preinscription
    data["formation"].statut_publication = "brouillon"
    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 409


def test_refuser_demande_deja_en_attente(donnees_preinscription):
    data = donnees_preinscription

    service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 409


def test_refuser_preinscription_deja_existante(donnees_preinscription):
    data = donnees_preinscription

    preinscription = Preinscription(
        utilisateur_id=data["candidat"].id,
        formation_id=data["formation"].id,
        statut="brouillon",
        consentement=True,
    )
    data["db"].add(preinscription)
    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 409


def test_limite_de_cinq_demandes_par_heure(donnees_preinscription):
    data = donnees_preinscription
    maintenant = datetime.now(timezone.utc)

    for index in range(service.MAX_DEMANDES_PAR_HEURE):
        token_factice = f"token-factice-{index}"
        data["db"].add(
            ConfirmationPreinscription(
                token_hash=sha256(token_factice.encode("utf-8")).hexdigest(),
                utilisateur_id=data["candidat"].id,
                conversation_id=data["conversation"].id,
                formation_id=data["formation"].id,
                date_creation=maintenant - timedelta(minutes=index),
                date_expiration=maintenant + timedelta(minutes=10),
            )
        )

    data["db"].flush()

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.demander_confirmation(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            data["formation"].id,
        )

    assert erreur.value.status_code == 429
    assert "Trop de demandes" in erreur.value.message


def test_annuler_confirmation_en_attente(donnees_preinscription):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    resultat = service.annuler_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
    )

    assert resultat["statut"] == "annulee"

    confirmation = data["db"].query(
        ConfirmationPreinscription
    ).filter_by(id=demande["confirmation_id"]).one()

    assert confirmation.date_annulation is not None
    assert confirmation.date_consommation is None

    with pytest.raises(PreinscriptionErreur) as erreur:
        service.confirmer_preinscription(
            data["db"],
            data["candidat"],
            data["conversation"].id,
            demande["token"],
            True,
        )

    assert erreur.value.status_code == 409


def test_annuler_confirmation_deja_annulee_est_idempotent(
    donnees_preinscription,
):
    data = donnees_preinscription

    demande = service.demander_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        data["formation"].id,
    )

    premier = service.annuler_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
    )

    deuxieme = service.annuler_confirmation(
        data["db"],
        data["candidat"],
        data["conversation"].id,
        demande["token"],
    )

    assert premier["statut"] == "annulee"
    assert deuxieme["statut"] == "annulee"


def test_purger_confirmations_expirees(donnees_preinscription):
    data = donnees_preinscription
    maintenant = datetime.now(timezone.utc)

    ancienne = ConfirmationPreinscription(
        token_hash=sha256(b"ancienne-confirmation").hexdigest(),
        utilisateur_id=data["candidat"].id,
        conversation_id=data["conversation"].id,
        formation_id=data["formation"].id,
        date_creation=maintenant - timedelta(days=40),
        date_expiration=maintenant - timedelta(days=39),
    )

    recente = ConfirmationPreinscription(
        token_hash=sha256(b"confirmation-recente").hexdigest(),
        utilisateur_id=data["candidat"].id,
        conversation_id=data["conversation"].id,
        formation_id=data["formation"].id,
        date_creation=maintenant - timedelta(days=2),
        date_expiration=maintenant - timedelta(days=1),
    )

    data["db"].add_all([ancienne, recente])
    data["db"].flush()

    ancienne_id = ancienne.id
    recente_id = recente.id

    nombre = service.purger_confirmations_expirees(
        data["db"],
        delai_jours=30,
        limite=100,
    )

    assert nombre == 1
    assert data["db"].get(
        ConfirmationPreinscription,
        ancienne_id,
    ) is None
    assert data["db"].get(
        ConfirmationPreinscription,
        recente_id,
    ) is not None
