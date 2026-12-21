"""Orientation personnalisée depuis l'interface (SA-87).

Même moteur que l'agent (`orientation_service`, calcul sans LLM). Le profil est envoyé dans la
requête et n'est pas enregistré : l'API est publique, sans compte, et ne lit jamais le profil d'un compte.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.orientation_public import (
    EtablissementResume, FormationEcartee, InformationManquante, OrientationRequest,
    OrientationResponse, Recommandation,
)
from app.services import orientation_service as service

router = APIRouter(prefix="/orientation", tags=["Orientation (SA-87)"])

AVERTISSEMENT = "Une recommandation n'est pas une décision d'admission."


@router.post("", response_model=OrientationResponse, summary="Formations recommandées pour un profil")
def orienter(data: OrientationRequest, db: Session = Depends(get_db)):
    resultat = service.recommander(db, data.en_profil())
    return OrientationResponse(
        complet=resultat.complet,
        informations_manquantes=[
            InformationManquante(champ=c, libelle=service.LIBELLES[c], question=service.QUESTIONS[c])
            for c in resultat.champs_manquants
        ],
        question=resultat.question,
        recommandations=[
            Recommandation(
                formation_id=ev.formation.id, code=ev.formation.code, nom=ev.formation.nom,
                cycle=ev.formation.cycle, duree_annees=ev.formation.duree_annees,
                etablissement=EtablissementResume(code=ev.etablissement.code, nom=ev.etablissement.nom),
                score=ev.score, compatibilite=service.compatibilite(ev.score),
                raisons=ev.raisons, prerequis=ev.prerequis, a_verifier=ev.a_verifier,
            )
            for ev in resultat.recommandations
        ],
        ecartees=[
            FormationEcartee(formation_id=ev.formation.id, nom=ev.formation.nom,
                             etablissement=ev.etablissement.code, raison=ev.exclusion or "")
            for ev in resultat.ecartees
        ],
        avertissement=AVERTISSEMENT,
        regles=service.VERSION_REGLES,
    )
