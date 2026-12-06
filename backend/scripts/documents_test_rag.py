"""Documents de test de la base vectorielle (SA-46) et vérification de la recherche.

Depuis le dossier backend (Ollama démarré avec le modèle bge-m3) :
    python -m scripts.documents_test_rag              # crée les documents de test, indexe, vérifie
    python -m scripts.documents_test_rag --nettoyer   # supprime les documents de test

Documents créés (titres commençant par « [TEST SA-46] ») :
    IIT  publié               frais du cycle préparatoire : 5800 TND          → doit être trouvé
    IIT  brouillon            projet de frais à 9999 TND                       → jamais trouvé
    IIT  publié puis retiré   ancien règlement, rattrapage code 1111           → jamais trouvé
    IIT  publié, 2 versions   v1 : dépôt avant le 1er juillet (ancienne)       → jamais trouvé
                              v2 : dépôt avant le 15 juillet (courante)        → doit être trouvé
    ISB  publié               master MPC : 7200 TND                            → trouvé, sauf filtre IIT

Code de sortie : 0 si toutes les vérifications passent, 1 sinon.
"""
from __future__ import annotations

import argparse
import io
import sys

from fastapi import UploadFile
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.catalogue import Etablissement
from app.models.document import Document, VersionDocument
from app.models.utilisateur import Utilisateur
from app.services import document_service, stockage_service
from app.services.embedding_service import EmbeddingError
from app.services.indexation_service import traiter_taches
from app.services.recherche_service import rechercher_passages

PREFIXE = "[TEST SA-46]"

FRAIS = ("Frais de scolarité 2026-2027\n\nLes frais de scolarité du cycle préparatoire intégré de l'IIT "
         "sont de 5800 TND par an. Le paiement peut se faire en trois tranches : septembre, janvier et avril. "
         "Une réduction de 10 % est accordée aux frères et sœurs inscrits la même année.")
BROUILLON = ("Projet de nouveaux tarifs\n\nDocument de travail non validé : les frais de scolarité du cycle "
             "préparatoire intégré passeraient à 9999 TND par an à partir de la rentrée prochaine.")
RETIRE = ("Ancien règlement des examens\n\nLes examens de rattrapage ont lieu en septembre. Pour s'inscrire "
          "au rattrapage, l'étudiant utilise le code de procédure 1111 auprès de la scolarité.")
CALENDRIER_V1 = ("Calendrier d'admission\n\nLe dépôt des dossiers de candidature en licence se fait en ligne "
                 "avant le 1er juillet. Les résultats sont annoncés par email.")
CALENDRIER_V2 = ("Calendrier d'admission\n\nLe dépôt des dossiers de candidature en licence se fait en ligne "
                 "avant le 15 juillet. Les résultats sont annoncés par email une semaine plus tard.")
ISB_MPC = ("Master professionnel MPC\n\nLe master professionnel MPC de l'ISB dure deux ans. Les frais de "
           "scolarité sont de 7200 TND par an. L'admission se fait sur étude de dossier et entretien.")

INTERDITS = ["9999", "1111", "1er juillet"]   # brouillon, document retiré, ancienne version


def _fichier(nom: str, texte: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(texte.encode("utf-8")), filename=nom)


def _responsable(db, code: str) -> Utilisateur:
    etab = db.scalar(select(Etablissement).where(Etablissement.code == code))
    user = db.scalar(select(Utilisateur).where(
        Utilisateur.role == "responsable", Utilisateur.etablissement_id == etab.id))
    if user is None:
        raise SystemExit(f"Aucun responsable pour {code} : lancez d'abord python -m scripts.seed")
    return user


def nettoyer(db) -> int:
    documents = db.scalars(select(Document).where(Document.titre.startswith(PREFIXE))).all()
    for document in documents:
        for version in db.scalars(select(VersionDocument).where(VersionDocument.document_id == document.id)):
            stockage_service.supprimer_fichier(version.url_fichier)
        db.delete(document)            # versions, passages et tâches suivent (ON DELETE CASCADE)
    db.commit()
    return len(documents)


def creer(db) -> None:
    iit, isb = _responsable(db, "IIT"), _responsable(db, "ISB")
    creer_doc = document_service.creer_document

    d = creer_doc(db, iit, _fichier("frais.txt", FRAIS), f"{PREFIXE} Frais de scolarité", "tarifs")
    document_service.publier_document(db, d)

    creer_doc(db, iit, _fichier("projet_tarifs.txt", BROUILLON), f"{PREFIXE} Projet de tarifs", "tarifs")

    d = creer_doc(db, iit, _fichier("reglement.txt", RETIRE), f"{PREFIXE} Ancien règlement", "reglement")
    document_service.publier_document(db, d)
    traiter_taches(db)                 # indexé pendant qu'il était publié…
    document_service.retirer_document(db, d)   # …puis retiré

    d = creer_doc(db, iit, _fichier("calendrier.txt", CALENDRIER_V1), f"{PREFIXE} Calendrier d'admission", "faq")
    document_service.publier_document(db, d)
    traiter_taches(db)                 # la version 1 est indexée…
    document_service.ajouter_version(db, d, _fichier("calendrier_v2.txt", CALENDRIER_V2), iit)  # …puis remplacée

    d = creer_doc(db, isb, _fichier("mpc.txt", ISB_MPC), f"{PREFIXE} Master MPC", "brochure")
    document_service.publier_document(db, d)


def verifier(db) -> bool:
    iit_id = db.scalar(select(Etablissement.id).where(Etablissement.code == "IIT"))
    questions = [
        ("Combien coûte le cycle préparatoire ?", {}, "5800 TND"),
        ("Quelle est la date limite de dépôt des dossiers ?", {}, "15 juillet"),
        ("Comment s'inscrire au rattrapage des examens ?", {}, None),
        ("Quels sont les frais du master MPC ?", {}, "7200 TND"),
        ("Quels sont les frais du master MPC ?", {"etablissement_id": iit_id}, None),
    ]
    ok = True
    for question, filtres, attendu in questions:
        trouves = rechercher_passages(db, question, k=5, **filtres)
        textes = " ".join(p.texte for p in trouves)
        print(f"\nQ : {question} {filtres or ''}")
        for p in trouves:
            print(f"   {p.score:.3f}  {p.source['citation']}")
        interdits = [mot for mot in INTERDITS if mot in textes]
        if interdits:
            print(f"   [ECHEC] contenu non autorisé renvoyé : {interdits}")
            ok = False
        if attendu and attendu not in textes:
            print(f"   [ECHEC] « {attendu} » attendu dans les résultats")
            ok = False
        if not filtres and attendu is None and trouves and "rattrapage" in trouves[0].texte:
            print("   [ECHEC] le règlement retiré est encore trouvé")
            ok = False
        if filtres and any(p.source["etablissement_id"] != iit_id for p in trouves):
            print("   [ECHEC] passage d'un autre établissement malgré le filtre")
            ok = False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nettoyer", action="store_true", help="supprime les documents de test et s'arrête")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        supprimes = nettoyer(db)
        if args.nettoyer:
            print(f"{supprimes} document(s) de test supprimé(s).")
            return 0
        try:
            creer(db)
            bilans = traiter_taches(db)
            for b in bilans:
                print(f"[{b.statut:8}] tâche {b.tache_id} {b.operation:12} document {b.document_id} : "
                      f"{b.nb_chunks} passages {b.message or ''}")
            if any(b.statut == "echec" for b in bilans):
                print("Indexation en échec : Ollama est-il démarré, avec le modèle bge-m3 ?")
                return 1
            ok = verifier(db)
        except EmbeddingError as exc:
            print(f"[ECHEC] {exc.message}")
            return 1
    print("\nRÉSULTAT :", "OK — seuls les documents publiés et autorisés sont renvoyés." if ok else "ÉCHEC")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())