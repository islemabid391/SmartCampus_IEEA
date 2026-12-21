"""Schémas de l'orientation personnalisée depuis l'interface (SA-87)."""
from pydantic import BaseModel, Field, field_validator


def _nettoyer(valeur: str | None) -> str | None:
    valeur = " ".join((valeur or "").split())
    return valeur or None


class OrientationRequest(BaseModel):
    """Profil saisi par le candidat. Tout est facultatif : ce qui manque est demandé en retour."""

    niveau_scolaire: str | None = Field(default=None, max_length=100)
    section_bac: str | None = Field(default=None, max_length=100)
    centres_interet: list[str] | str | None = None
    objectif_professionnel: str | None = Field(default=None, max_length=300)
    moyenne: float | None = Field(default=None, ge=0, le=20)

    @field_validator("niveau_scolaire", "section_bac", "objectif_professionnel")
    @classmethod
    def _texte(cls, v):
        return _nettoyer(v)

    @field_validator("centres_interet")
    @classmethod
    def _interets(cls, v):
        elements = [v] if isinstance(v, str) else (v or [])
        propres = [p for p in (_nettoyer(e) for e in elements) if p]
        if len(propres) > 5 or any(len(p) > 60 for p in propres):
            raise ValueError("5 centres d'intérêt au maximum, 60 caractères chacun")
        return propres or None

    def en_profil(self) -> dict:
        return {k: v for k, v in self.model_dump().items() if v not in (None, "", [])}


class InformationManquante(BaseModel):
    champ: str
    libelle: str
    question: str


class EtablissementResume(BaseModel):
    code: str
    nom: str


class Recommandation(BaseModel):
    formation_id: int
    code: str
    nom: str
    cycle: str
    duree_annees: int
    etablissement: EtablissementResume
    score: int
    compatibilite: str
    raisons: list[str]
    prerequis: list[str]
    a_verifier: list[str]


class FormationEcartee(BaseModel):
    formation_id: int
    nom: str
    etablissement: str
    raison: str


class OrientationResponse(BaseModel):
    complet: bool
    informations_manquantes: list[InformationManquante] = []
    question: str | None = None
    recommandations: list[Recommandation] = []
    ecartees: list[FormationEcartee] = []
    avertissement: str
    regles: str
