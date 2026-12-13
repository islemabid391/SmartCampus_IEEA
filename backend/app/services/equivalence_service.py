"""Service métier de gestion des dossiers, documents et matières d'équivalence (SA-70)."""

from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
import uuid

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalogue import Formation
from app.models.equivalence import DocumentEquivalence, MatiereCandidat
from app.models.utilisateur import DemandeEquivalence, Utilisateur
from app.services.extraction.service import extraire_document

EXTENSIONS_AUTORISEES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
TAILLE_MAX_OCTETS = 10 * 1024 * 1024  # 10 Mo
DOSSIER_STOCKAGE_PRIVE = Path("/app/storage/equivalences")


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
    """Appelle extraire_document de app.services.extraction.service."""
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


def _parser_matieres_depuis_texte(texte: str) -> list[dict]:
    """Extrait des propositions structurées de matières depuis le texte extrait."""
    propositions: list[dict] = []
    lignes = [l.strip(" \t-•*") for l in (texte or "").splitlines() if l.strip()]

    for ligne in lignes:
        if len(ligne) < 3:
            continue
        if re.fullmatch(r"(page\s+\d+(\s*/\s*\d+)?|relev[ée]\s+de\s+notes?)", ligne.lower()):
            continue

        parties = [p.strip() for p in re.split(r"\s+\|\s+|\s+;\s+", ligne) if p.strip()]
        intitule = parties[0][:255]

        credits: Decimal | None = None
        volume_horaire: Decimal | None = None
        note: Decimal | None = None
        description_parts: list[str] = []

        for part in parties[1:]:
            m_cred = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:ects|cr[ée]dits?)", part.lower())
            m_vol = re.search(r"(\d+(?:[.,]\d+)?)\s*h", part.lower())
            m_note = re.search(r"(?:note\s*[:=]?\s*)?(\d+(?:[.,]\d+)?)\s*/\s*20", part.lower())

            if m_cred and credits is None:
                try:
                    credits = Decimal(m_cred.group(1).replace(",", "."))
                except InvalidOperation:
                    pass
            elif m_vol and volume_horaire is None:
                try:
                    volume_horaire = Decimal(m_vol.group(1).replace(",", "."))
                except InvalidOperation:
                    pass
            elif m_note and note is None:
                try:
                    val_note = Decimal(m_note.group(1).replace(",", "."))
                    if Decimal("0") <= val_note <= Decimal("20"):
                        note = val_note
                except InvalidOperation:
                    pass
            else:
                description_parts.append(part)

        confiance = (
            "haute"
            if (credits is not None or volume_horaire is not None or note is not None)
            else "faible"
        )
        propositions.append(
            {
                "intitule": intitule,
                "description": " - ".join(description_parts) if description_parts else None,
                "credits": credits,
                "volume_horaire": volume_horaire,
                "note": note,
                "confiance": confiance,
            }
        )

    return propositions


def deposer_document_equivalence(
    db: Session,
    demande: DemandeEquivalence,
    utilisateur: Utilisateur,
    fichier: UploadFile,
    type_document: str,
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

    texte_extrait, avertissements = _extraire_texte_fichier(contenu, nom_affichage)
    propositions = _parser_matieres_depuis_texte(texte_extrait)

    if not texte_extrait.strip():
        document.statut_extraction = "illisible"
        document.message_extraction = "Aucun texte exploitable n'a pu être extrait du fichier."
        avertissements.append(document.message_extraction)
    elif not propositions:
        document.statut_extraction = "partielle"
        document.message_extraction = (
            "Texte extrait mais aucune matière structurée n'a été détectée automatiquement."
        )
        avertissements.append(document.message_extraction)
    else:
        document.statut_extraction = "ok"
        document.message_extraction = f"{len(propositions)} matière(s) extraite(s) automatiquement."

    matieres_creees: list[MatiereCandidat] = []
    for prop in propositions:
        matiere = MatiereCandidat(
            demande_id=demande.id,
            document_id=document.id,
            intitule=prop["intitule"],
            description=prop["description"],
            credits=prop["credits"],
            volume_horaire=prop["volume_horaire"],
            note=prop["note"],
            origine="extraite",
            confiance=prop["confiance"],
        )
        db.add(matiere)
        matieres_creees.append(matiere)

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
