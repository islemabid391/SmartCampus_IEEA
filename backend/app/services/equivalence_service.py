"""Service métier de gestion des dossiers, documents et matières d'équivalence (SA-70)."""

from decimal import Decimal
import hashlib
from pathlib import Path
import uuid

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalogue import Formation
from app.models.equivalence import DocumentEquivalence, MatiereCandidat
from app.models.utilisateur import DemandeEquivalence, Utilisateur
from app.services.extraction.service import extraire_document
from app.services.extraction_matieres import PROMPT_EXTRACTION, valider_matieres
from app.services.llm_service import appeler_llm

EXTENSIONS_AUTORISEES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
TAILLE_MAX_OCTETS = 10 * 1024 * 1024  # 10 Mo
DOSSIER_STOCKAGE_PRIVE = Path("/app/storage/equivalences")
MAX_CARACTERES_SOURCE = 12_000
SEUIL_CARACTERES_LISIBLES = 30


def _verifier_formation_eligible(db: Session, formation_id: int) -> Formation:
    formation = db.scalar(select(Formation).where(Formation.id == formation_id))
    if formation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Formation introuvable.",
        )

    statut_pub = (formation.statut_publication or "").strip().lower()
    if statut_pub not in {"publie", "publiée", "published"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La formation cible doit être publiée.",
        )

    cycle_val = (formation.cycle or "").strip().lower()
    nom_val = (formation.nom or "").strip().lower()
    est_ingenieur = (
        "ingenieur" in cycle_val
        or "ingénieur" in cycle_val
        or "ingenieur" in nom_val
        or "ingénieur" in nom_val
    )
    if not est_ingenieur:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La formation cible doit appartenir au cycle ingénieur.",
        )

    return formation


def creer_demande_equivalence(
    db: Session,
    utilisateur: Utilisateur,
    formation_id: int,
    diplome_origine: str,
) -> DemandeEquivalence:
    _verifier_formation_eligible(db, formation_id)

    demande = DemandeEquivalence(
        utilisateur_id=utilisateur.id,
        formation_id=formation_id,
        diplome_origine=diplome_origine.strip(),
        statut="en_attente",
        decision=None,
    )
    db.add(demande)
    db.commit()
    db.refresh(demande)
    return demande


def lister_demandes_candidat(db: Session, utilisateur_id: int) -> list[DemandeEquivalence]:
    stmt = (
        select(DemandeEquivalence)
        .where(DemandeEquivalence.utilisateur_id == utilisateur_id)
        .order_by(DemandeEquivalence.date_creation.desc(), DemandeEquivalence.id.desc())
    )
    return list(db.scalars(stmt).all())


def get_demande_candidat_ou_404(
    db: Session,
    demande_id: int,
    utilisateur_id: int,
) -> DemandeEquivalence:
    demande = db.scalar(
        select(DemandeEquivalence).where(
            DemandeEquivalence.id == demande_id,
            DemandeEquivalence.utilisateur_id == utilisateur_id,
        )
    )
    if demande is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dossier d'équivalence introuvable.",
        )
    return demande


def lister_documents_demande(db: Session, demande_id: int) -> list[DocumentEquivalence]:
    stmt = (
        select(DocumentEquivalence)
        .where(DocumentEquivalence.demande_id == demande_id)
        .order_by(DocumentEquivalence.date_depot.desc(), DocumentEquivalence.id.desc())
    )
    return list(db.scalars(stmt).all())


def lister_matieres_demande(db: Session, demande_id: int) -> list[MatiereCandidat]:
    stmt = (
        select(MatiereCandidat)
        .where(MatiereCandidat.demande_id == demande_id)
        .order_by(MatiereCandidat.id.asc())
    )
    return list(db.scalars(stmt).all())


def _valider_et_lire_fichier(fichier: UploadFile) -> tuple[bytes, str, str]:
    nom_original = fichier.filename or ""
    ext = Path(nom_original).suffix.lower()
    if ext not in EXTENSIONS_AUTORISEES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Seuls les fichiers PDF et DOCX sont acceptés.",
        )

    contenu = fichier.file.read()
    if not contenu:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le fichier déposé est vide.",
        )

    if len(contenu) > TAILLE_MAX_OCTETS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="La taille du fichier dépasse la limite autorisée (10 Mo).",
        )

    mime_type = EXTENSIONS_AUTORISEES[ext]
    return contenu, ext, mime_type


def _extraire_texte_fichier(contenu: bytes, nom_fichier: str) -> tuple[str, list[str]]:
    """Appelle extraire_document du service d'extraction (SA-44)."""
    avertissements: list[str] = []
    doc_extrait = extraire_document(contenu, nom_fichier=nom_fichier)

    morceaux: list[str] = []
    for sec in getattr(doc_extrait, "sections", None) or []:
        titre = (getattr(sec, "titre", None) or "").strip()
        texte_sec = (getattr(sec, "texte", None) or "").strip()
        if titre and texte_sec:
            morceaux.append(f"{titre}\n{texte_sec}")
        elif texte_sec:
            morceaux.append(texte_sec)
        elif titre:
            morceaux.append(titre)

    for av in getattr(doc_extrait, "avertissements", None) or []:
        msg = getattr(av, "message", None) or str(av)
        if msg and msg not in avertissements:
            avertissements.append(msg)

    return "\n".join(morceaux), avertissements


def _appeler_llm_extraction(texte_tronque: str, llm_fn=None) -> str:
    messages = [
        {"role": "system", "content": PROMPT_EXTRACTION},
        {"role": "user", "content": texte_tronque},
    ]
    caller = llm_fn if callable(llm_fn) else appeler_llm
    reponse = caller(messages)
    if isinstance(reponse, str):
        return reponse
    if isinstance(reponse, dict):
        return str(reponse.get("texte") or reponse.get("content") or "")
    return str(getattr(reponse, "texte", "") or "")


def deposer_document_equivalence(
    db: Session,
    demande: DemandeEquivalence,
    utilisateur: Utilisateur,
    fichier: UploadFile,
    type_document: str,
    llm_fn=None,
) -> tuple[DocumentEquivalence, list[MatiereCandidat], list[str]]:
    if not utilisateur.consentement_rgpd:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le consentement RGPD est obligatoire avant le dépôt de documents personnels.",
        )

    type_doc = type_document.strip().lower()
    if type_doc not in {"releve", "programme"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le type_document doit être 'releve' ou 'programme'.",
        )

    contenu, ext, mime_type = _valider_et_lire_fichier(fichier)
    empreinte = hashlib.sha256(contenu).hexdigest()

    # 1. Enregistrer le fichier (nom UUID) et la ligne document_equivalence
    repertoire_cible = DOSSIER_STOCKAGE_PRIVE / str(demande.id)
    repertoire_cible.mkdir(parents=True, exist_ok=True)
    nom_stockage = f"{uuid.uuid4().hex}{ext}"
    chemin_complet = repertoire_cible / nom_stockage
    chemin_complet.write_bytes(contenu)

    nom_affichage = Path(fichier.filename or f"document{ext}").name[:255]

    document = DocumentEquivalence(
        demande_id=demande.id,
        type_document=type_doc,
        nom_fichier=nom_affichage,
        chemin_fichier=str(chemin_complet),
        mime_type=mime_type,
        taille_octets=len(contenu),
        empreinte=empreinte,
        statut_extraction="en_attente",
        message_extraction=None,
    )
    db.add(document)
    db.flush()

    # 2. Extraire le texte avec le service de SA-44
    texte_extrait, avertissements = _extraire_texte_fichier(contenu, nom_affichage)
    texte_nettoye = (texte_extrait or "").strip()

    if len(texte_nettoye) < SEUIL_CARACTERES_LISIBLES:
        document.statut_extraction = "illisible"
        msg = (
            "Le document contient peu ou pas de texte exploitable : "
            "veuillez saisir vos matières manuellement."
        )
        document.message_extraction = msg
        avertissements.append(msg)
        db.commit()
        db.refresh(document)
        return document, [], avertissements

    # 3. Appeler le LLM avec PROMPT_EXTRACTION et le texte tronqué
    texte_source = texte_nettoye[:MAX_CARACTERES_SOURCE]
    if len(texte_nettoye) > MAX_CARACTERES_SOURCE:
        avertissements.append(
            f"Texte tronqué à {MAX_CARACTERES_SOURCE} caractères pour l'analyse automatique."
        )

    try:
        reponse_llm = _appeler_llm_extraction(texte_source, llm_fn=llm_fn)
        # 4. Passer la réponse par valider_matieres(reponse_llm, texte_source)
        matieres_validees = valider_matieres(reponse_llm, texte_source)
    except Exception as exc:
        # Résilience : garder le fichier, passer en 'partielle' sans faire échouer le dépôt
        document.statut_extraction = "partielle"
        msg = (
            "Extraction automatique indisponible : "
            "le document est conservé, vous pouvez saisir vos matières manuellement."
        )
        document.message_extraction = msg
        avertissements.append(f"{msg} ({exc})")
        db.commit()
        db.refresh(document)
        return document, [], avertissements

    # 5. Enregistrer les matiere_candidat avec leur confiance
    matieres_creees: list[MatiereCandidat] = []
    for item in matieres_validees:
        matiere = MatiereCandidat(
            demande_id=demande.id,
            document_id=document.id,
            intitule=item["intitule"],
            description=item["description"],
            credits=item["credits"],
            volume_horaire=item["volume_horaire"],
            note=item["note"],
            origine="extraite",
            confiance=item["confiance"],
        )
        db.add(matiere)
        matieres_creees.append(matiere)

    if matieres_creees:
        document.statut_extraction = "ok"
        document.message_extraction = (
            f"{len(matieres_creees)} matière(s) extraite(s) et validée(s)."
        )
    else:
        document.statut_extraction = "partielle"
        msg = (
            "Aucune matière validée automatiquement : "
            "vous pouvez saisir ou corriger vos matières manuellement."
        )
        document.message_extraction = msg
        avertissements.append(msg)

    db.commit()
    db.refresh(document)
    for m in matieres_creees:
        db.refresh(m)

    return document, matieres_creees, avertissements


def ajouter_matiere_candidat(
    db: Session,
    demande_id: int,
    intitule: str,
    description: str | None = None,
    credits: Decimal | None = None,
    volume_horaire: Decimal | None = None,
    note: Decimal | None = None,
    document_id: int | None = None,
) -> MatiereCandidat:
    if document_id is not None:
        doc = db.scalar(
            select(DocumentEquivalence).where(
                DocumentEquivalence.id == document_id,
                DocumentEquivalence.demande_id == demande_id,
            )
        )
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document associé introuvable dans ce dossier.",
            )

    matiere = MatiereCandidat(
        demande_id=demande_id,
        document_id=document_id,
        intitule=intitule.strip(),
        description=description.strip() if description else None,
        credits=credits,
        volume_horaire=volume_horaire,
        note=note,
        origine="ajoutee",
        confiance="haute",
    )
    db.add(matiere)
    db.commit()
    db.refresh(matiere)
    return matiere


def corriger_matiere_candidat(
    db: Session,
    demande_id: int,
    matiere_id: int,
    intitule: str | None = None,
    description: str | None = None,
    credits: Decimal | None = None,
    volume_horaire: Decimal | None = None,
    note: Decimal | None = None,
    modifier_description: bool = False,
    modifier_credits: bool = False,
    modifier_volume: bool = False,
    modifier_note: bool = False,
) -> MatiereCandidat:
    matiere = db.scalar(
        select(MatiereCandidat).where(
            MatiereCandidat.id == matiere_id,
            MatiereCandidat.demande_id == demande_id,
        )
    )
    if matiere is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Matière introuvable dans ce dossier.",
        )

    if intitule is not None:
        matiere.intitule = intitule.strip()
    if modifier_description:
        matiere.description = description.strip() if description else None
    if modifier_credits:
        matiere.credits = credits
    if modifier_volume:
        matiere.volume_horaire = volume_horaire
    if modifier_note:
        matiere.note = note

    matiere.origine = "corrigee"
    matiere.confiance = "haute"

    db.commit()
    db.refresh(matiere)
    return matiere


def supprimer_matiere_candidat(db: Session, demande_id: int, matiere_id: int) -> None:
    matiere = db.scalar(
        select(MatiereCandidat).where(
            MatiereCandidat.id == matiere_id,
            MatiereCandidat.demande_id == demande_id,
        )
    )
    if matiere is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Matière introuvable dans ce dossier.",
        )

    db.delete(matiere)
    db.commit()
