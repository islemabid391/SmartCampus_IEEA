"""Consultation publique du catalogue : formations, prérequis, frais (SA-86).

Lecture seule, sans authentification. Seules les données publiées et valides sont exposées.
"""
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.catalogue_public import (
    ConditionPublique,
    EtablissementPublic,
    FormationDetail,
    FormationResume,
    PasserellePublique,
    SpecialitePublique,
    TarifPublic,
)
from app.services import catalogue_service
from app.services.condition_admission_service import get_conditions_admission_officielles
from app.services.tarif_service import get_tarifs_officiels

router = APIRouter(prefix="/formations", tags=["Catalogue public"])

LIMITE_MAX = 200


def _resume_commun(formation, etablissement) -> dict:
    return dict(
        id=formation.id,
        code=formation.code,
        nom=formation.nom,
        cycle=formation.cycle,
        duree_annees=formation.duree_annees,
        modalites=formation.modalites,
        langue=formation.langue,
        description=formation.description,
        etablissement=EtablissementPublic.model_validate(etablissement),
    )


@router.get("", response_model=list[FormationResume], summary="Lister les formations publiées")
def lister_formations(
    cycle: str | None = Query(default=None, pattern="^(licence|prepa|ingenieur|autre)$"),
    etablissement: str | None = Query(default=None, max_length=30, description="Code : IIT, ISB, ISA..."),
    q: str | None = Query(default=None, max_length=100, description="Domaine ou mot-clé"),
    limite: int = Query(default=LIMITE_MAX, ge=1, le=LIMITE_MAX),
    db: Session = Depends(get_db),
):
    lignes = catalogue_service.lister_formations_publiees(
        db, cycle=cycle, etablissement_code=etablissement, recherche=q, limite=limite
    )
    ids = [f.id for f, _ in lignes]
    specialites = catalogue_service.get_specialites_par_formation(db, ids)
    tarifs: dict[int, TarifPublic] = {}
    for t in get_tarifs_officiels(db):
        if t.formation_id in ids and t.formation_id not in tarifs:
            tarifs[t.formation_id] = TarifPublic.model_validate(t)
    return [
        FormationResume(
            **_resume_commun(f, e),
            specialites=specialites.get(f.id, []),
            tarif=tarifs.get(f.id),
        )
        for f, e in lignes
    ]


@router.get("/{formation_id}", response_model=FormationDetail, summary="Fiche complète d'une formation")
def lire_formation(formation_id: int = Path(gt=0), db: Session = Depends(get_db)):
    ligne = catalogue_service.get_formation_publiee(db, formation_id)
    if ligne is None:
        raise HTTPException(status_code=404, detail="Formation introuvable")
    f, e = ligne
    specialites = catalogue_service.get_specialites(db, f.id)
    tarifs = [TarifPublic.model_validate(t) for t in get_tarifs_officiels(db, f.id)]
    return FormationDetail(
        **_resume_commun(f, e),
        specialites=[s.nom for s in specialites],
        tarif=tarifs[0] if tarifs else None,
        debouches=f.debouches,
        source_url=f.source_url,
        programme=[SpecialitePublique.model_validate(s) for s in specialites],
        prerequis=[
            ConditionPublique.model_validate(c)
            for c in get_conditions_admission_officielles(db, f.id)
        ],
        tarifs=tarifs,
        passerelles=[
            PasserellePublique.model_validate(p)
            for p in catalogue_service.get_passerelles_publiees(db, f.id)
        ],
    )
