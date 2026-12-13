"""Endpoints candidat pour les dossiers et matières d'équivalence (SA-70)."""

from fastapi import APIRouter, Depends, File, Form, Path, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat
from app.models.utilisateur import Utilisateur
from app.schemas.equivalence import (
    DemandeEquivalenceCreate,
    DemandeEquivalenceDetail,
    DemandeEquivalenceResume,
    DepotDocumentEquivalenceResponse,
    MatiereCandidatCreate,
    MatiereCandidatResponse,
    MatiereCandidatUpdate,
)
from app.services import equivalence_service

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_candidat, require_roles
from app.models.utilisateur import Utilisateur
from app.schemas.rapport_equivalence import (
    MENTION_INDICATIVE,
    DecisionEquivalenceRequest,
    RapportEquivalenceResponse,
    RapportSommaireResponse,
)
from app.services import equivalence_service, rapport_service

responsable_router = APIRouter(
    prefix="/responsable/equivalences",
    tags=["Équivalences (Responsable)"],
)
require_responsable = require_roles("responsable")


router = APIRouter(prefix="/me/equivalences", tags=["Équivalences (Candidat)"])


@router.post(
    "",
    response_model=DemandeEquivalenceResume,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un dossier de demande d'équivalence",
)
def creer_demande(
    payload: DemandeEquivalenceCreate,
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    return equivalence_service.creer_demande_equivalence(
        db=db,
        utilisateur=utilisateur,
        formation_id=payload.formation_id,
        diplome_origine=payload.diplome_origine,
    )


@router.get(
    "",
    response_model=list[DemandeEquivalenceResume],
    summary="Lister mes dossiers d'équivalence",
)
def lister_demandes(
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    return equivalence_service.lister_demandes_candidat(db=db, utilisateur_id=utilisateur.id)


@router.get(
    "/{demande_id}",
    response_model=DemandeEquivalenceDetail,
    summary="Consulter le détail de mon dossier d'équivalence",
)
def consulter_demande(
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    documents = equivalence_service.lister_documents_demande(db=db, demande_id=demande.id)
    matieres = equivalence_service.lister_matieres_demande(db=db, demande_id=demande.id)
    return DemandeEquivalenceDetail(
        id=demande.id,
        utilisateur_id=demande.utilisateur_id,
        formation_id=demande.formation_id,
        diplome_origine=demande.diplome_origine,
        statut=demande.statut,
        decision=demande.decision,
        date_creation=demande.date_creation,
        documents=documents,
        matieres=matieres,
    )


@router.post(
    "/{demande_id}/documents",
    response_model=DepotDocumentEquivalenceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Déposer un relevé ou programme de matières et extraire les matières",
)
def deposer_document(
    demande_id: int = Path(gt=0),
    fichier: UploadFile = File(...),
    type_document: str = Form(...),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    document, matieres, avertissements = equivalence_service.deposer_document_equivalence(
        db=db,
        demande=demande,
        utilisateur=utilisateur,
        fichier=fichier,
        type_document=type_document,
    )
    return DepotDocumentEquivalenceResponse(
        document=document,
        matieres_proposees=matieres,
        avertissements=avertissements,
    )


@router.patch(
    "/{demande_id}/matieres/{matiere_id}",
    response_model=MatiereCandidatResponse,
    summary="Corriger une matière extraite ou ajoutée",
)
def corriger_matiere(
    payload: MatiereCandidatUpdate,
    demande_id: int = Path(gt=0),
    matiere_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    champs = payload.model_fields_set
    return equivalence_service.corriger_matiere_candidat(
        db=db,
        demande_id=demande.id,
        matiere_id=matiere_id,
        intitule=payload.intitule if "intitule" in champs else None,
        description=payload.description if "description" in champs else None,
        credits=payload.credits if "credits" in champs else None,
        volume_horaire=payload.volume_horaire if "volume_horaire" in champs else None,
        note=payload.note if "note" in champs else None,
        modifier_description="description" in champs,
        modifier_credits="credits" in champs,
        modifier_volume="volume_horaire" in champs,
        modifier_note="note" in champs,
    )


@router.post(
    "/{demande_id}/matieres",
    response_model=MatiereCandidatResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter manuellement une matière au dossier",
)
def ajouter_matiere(
    payload: MatiereCandidatCreate,
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    return equivalence_service.ajouter_matiere_candidat(
        db=db,
        demande_id=demande.id,
        intitule=payload.intitule,
        description=payload.description,
        credits=payload.credits,
        volume_horaire=payload.volume_horaire,
        note=payload.note,
        document_id=payload.document_id,
    )


@router.delete(
    "/{demande_id}/matieres/{matiere_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une matière du dossier",
)
def supprimer_matiere(
    demande_id: int = Path(gt=0),
    matiere_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    demande = equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    equivalence_service.supprimer_matiere_candidat(
        db=db,
        demande_id=demande.id,
        matiere_id=matiere_id,
    )
    return None


def _assembler_rapport_response(rapport, correspondances) -> RapportEquivalenceResponse:
    return RapportEquivalenceResponse(
        id=rapport.id,
        demande_id=rapport.demande_id,
        version=rapport.version,
        formation_cible_id=rapport.formation_cible_id,
        taux_indicatif=rapport.taux_indicatif,
        methode=rapport.methode,
        avertissements=list(rapport.avertissements or []),
        statut=rapport.statut,
        decide_par_id=rapport.decide_par_id,
        date_decision=rapport.date_decision,
        commentaire_decision=rapport.commentaire_decision,
        date_generation=rapport.date_generation,
        mention_legale=MENTION_INDICATIVE,
        correspondances=correspondances,
    )


@router.post(
    "/{demande_id}/analyse",
    response_model=RapportEquivalenceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Générer le rapport d'analyse d'équivalence (estimation indicative)",
)
def lancer_analyse_candidat(
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    rapport, correspondances = rapport_service.generer_rapport(db=db, demande_id=demande_id)
    return _assembler_rapport_response(rapport, correspondances)


@router.get(
    "/{demande_id}/rapport",
    response_model=RapportEquivalenceResponse,
    summary="Consulter mon rapport d'équivalence (estimation indicative, non officielle)",
)
def consulter_rapport_candidat(
    demande_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    equivalence_service.get_demande_candidat_ou_404(
        db=db,
        demande_id=demande_id,
        utilisateur_id=utilisateur.id,
    )
    rapport, correspondances = rapport_service.consulter_dernier_rapport(
        db=db,
        demande_id=demande_id,
    )
    return _assembler_rapport_response(rapport, correspondances)


@responsable_router.get(
    "",
    response_model=list[RapportSommaireResponse],
    summary="Lister les rapports d'équivalence de mon établissement",
)
def lister_rapports_a_examiner(
    statut: str = Query(default="a_examiner"),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    rapports = rapport_service.lister_rapports_responsable(
        db=db,
        responsable=responsable,
        statut=statut,
    )
    return [
        RapportSommaireResponse(
            id=r.id,
            demande_id=r.demande_id,
            version=r.version,
            formation_cible_id=r.formation_cible_id,
            taux_indicatif=r.taux_indicatif,
            statut=r.statut,
            date_generation=r.date_generation,
            mention_legale=MENTION_INDICATIVE,
        )
        for r in rapports
    ]


@responsable_router.get(
    "/{demande_id}/rapport",
    response_model=RapportEquivalenceResponse,
    summary="Consulter le détail complet d'un rapport d'équivalence",
)
def consulter_rapport_responsable(
    demande_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    rapport, correspondances = rapport_service.consulter_dernier_rapport(
        db=db,
        demande_id=demande_id,
    )
    rapport_service._verifier_etablissement_responsable(
        db=db,
        responsable=responsable,
        formation_id=rapport.formation_cible_id,
    )
    return _assembler_rapport_response(rapport, correspondances)


@responsable_router.post(
    "/{demande_id}/decision",
    response_model=RapportEquivalenceResponse,
    summary="Valider ou refuser un rapport d'équivalence",
)
def decider_rapport_responsable(
    payload: DecisionEquivalenceRequest,
    demande_id: int = Path(gt=0),
    responsable: Utilisateur = Depends(require_responsable),
    db: Session = Depends(get_db),
):
    rapport, correspondances = rapport_service.decider_rapport(
        db=db,
        demande_id=demande_id,
        responsable=responsable,
        decision=payload.decision,
        commentaire=payload.commentaire,
    )
    return _assembler_rapport_response(rapport, correspondances)

