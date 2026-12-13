"""Service de génération de rapport et de décision humaine sur l'équivalence (SA-72)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalogue import Formation
from app.models.equivalence import (
    CorrespondanceEquivalence,
    MatiereCandidat,
    RapportEquivalence,
)
from app.models.utilisateur import DemandeEquivalence, Utilisateur
from app.services.comparaison_service import analyser


def _get_demande_ou_404(db: Session, demande_id: int) -> DemandeEquivalence:
    demande = db.scalar(select(DemandeEquivalence).where(DemandeEquivalence.id == demande_id))
    if demande is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dossier d'équivalence introuvable.",
        )
    return demande


def _verifier_etablissement_responsable(
    db: Session,
    responsable: Utilisateur,
    formation_id: int,
) -> Formation:
    formation = db.scalar(select(Formation).where(Formation.id == formation_id))
    if formation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Formation cible introuvable.",
        )

    etab_resp = getattr(responsable, "etablissement_id", None)
    etab_form = getattr(formation, "etablissement_id", None)
    if etab_resp is None or etab_form is None or etab_resp != etab_form:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès refusé : cette formation n'appartient pas à votre établissement.",
        )
    return formation


def generer_rapport(
    db: Session,
    demande_id: int,
) -> tuple[RapportEquivalence, list[CorrespondanceEquivalence]]:
    """Génère une nouvelle version de rapport d'équivalence et passe le dossier à en_cours."""
    demande = _get_demande_ou_404(db, demande_id)

    nb_matieres = (
        db.scalar(
            select(func.count(MatiereCandidat.id)).where(
                MatiereCandidat.demande_id == demande.id
            )
        )
        or 0
    )
    if nb_matieres < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Au moins une matière doit être présente dans le dossier avant l'analyse.",
        )

    resultat = analyser(db, demande_id=demande.id, formation_id=demande.formation_id)

    max_ver = db.scalar(
        select(func.max(RapportEquivalence.version)).where(
            RapportEquivalence.demande_id == demande.id
        )
    )
    prochaine_version = int(max_ver or 0) + 1

    methode = (
        "embeddings_et_lexical_avec_repli"
        if resultat.avertissements
        else "embeddings_et_lexical"
    )

    rapport = RapportEquivalence(
        demande_id=demande.id,
        version=prochaine_version,
        formation_cible_id=demande.formation_id,
        taux_indicatif=Decimal(str(resultat.taux_indicatif)),
        methode=methode,
        avertissements=list(resultat.avertissements),
        statut="a_examiner",
        decide_par_id=None,
        date_decision=None,
        commentaire_decision=None,
    )
    db.add(rapport)
    db.flush()

    correspondances_orm: list[CorrespondanceEquivalence] = []
    for corr in resultat.correspondances:
        justif = (
            f"Statut {corr.statut} (score global {corr.score_global:.2f}, "
            f"contenu {corr.score_contenu:.2f})"
            + (
                f" — matière candidate : {corr.matiere_candidat_intitule}"
                if corr.matiere_candidat_intitule
                else " — aucune matière candidate correspondante"
            )
        )
        orm_corr = CorrespondanceEquivalence(
            rapport_id=rapport.id,
            matiere_officielle_id=corr.matiere_officielle_id,
            matiere_candidat_id=corr.matiere_candidat_id,
            score_contenu=Decimal(str(corr.score_contenu)),
            score_credits=(
                Decimal(str(corr.score_credits)) if corr.score_credits is not None else None
            ),
            score_volume=(
                Decimal(str(corr.score_volume)) if corr.score_volume is not None else None
            ),
            score_global=Decimal(str(corr.score_global)),
            statut=corr.statut,
            justification=justif,
        )
        db.add(orm_corr)
        correspondances_orm.append(orm_corr)

    demande.statut = "en_cours"
    db.commit()
    db.refresh(rapport)
    for c in correspondances_orm:
        db.refresh(c)

    return rapport, correspondances_orm


def consulter_dernier_rapport(
    db: Session,
    demande_id: int,
) -> tuple[RapportEquivalence, list[CorrespondanceEquivalence]]:
    _get_demande_ou_404(db, demande_id)

    rapport = db.scalar(
        select(RapportEquivalence)
        .where(RapportEquivalence.demande_id == demande_id)
        .order_by(RapportEquivalence.version.desc(), RapportEquivalence.id.desc())
    )
    if rapport is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Aucun rapport d'équivalence généré pour ce dossier.",
        )

    correspondances = list(
        db.scalars(
            select(CorrespondanceEquivalence)
            .where(CorrespondanceEquivalence.rapport_id == rapport.id)
            .order_by(CorrespondanceEquivalence.id.asc())
        ).all()
    )
    return rapport, correspondances


def lister_rapports_responsable(
    db: Session,
    responsable: Utilisateur,
    statut: str = "a_examiner",
) -> list[RapportEquivalence]:
    etab_resp = getattr(responsable, "etablissement_id", None)
    if etab_resp is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Aucun établissement rattaché à ce responsable.",
        )

    stmt = (
        select(RapportEquivalence)
        .join(Formation, Formation.id == RapportEquivalence.formation_cible_id)
        .where(
            RapportEquivalence.statut == statut,
            Formation.etablissement_id == etab_resp,
        )
        .order_by(RapportEquivalence.date_generation.desc(), RapportEquivalence.id.desc())
    )
    return list(db.scalars(stmt).all())


def decider_rapport(
    db: Session,
    demande_id: int,
    responsable: Utilisateur,
    decision: str,
    commentaire: str | None = None,
) -> tuple[RapportEquivalence, list[CorrespondanceEquivalence]]:
    demande = _get_demande_ou_404(db, demande_id)
    _verifier_etablissement_responsable(db, responsable, demande.formation_id)

    rapport = db.scalar(
        select(RapportEquivalence)
        .where(RapportEquivalence.demande_id == demande.id)
        .order_by(RapportEquivalence.version.desc(), RapportEquivalence.id.desc())
    )
    if rapport is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rapport introuvable pour ce dossier.",
        )

    if rapport.statut != "a_examiner":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"La décision est impossible : le rapport est déjà dans l'état '{rapport.statut}'.",
        )

    rapport.statut = decision
    rapport.decide_par_id = responsable.id
    rapport.date_decision = datetime.now(timezone.utc)
    rapport.commentaire_decision = commentaire.strip() if commentaire else None

    if decision == "valide":
        demande.statut = "acceptee"
        demande.decision = "valide"
    elif decision == "refuse":
        demande.statut = "refusee"
        demande.decision = "refuse"

    db.commit()
    db.refresh(rapport)

    correspondances = list(
        db.scalars(
            select(CorrespondanceEquivalence)
            .where(CorrespondanceEquivalence.rapport_id == rapport.id)
            .order_by(CorrespondanceEquivalence.id.asc())
        ).all()
    )
    return rapport, correspondances
