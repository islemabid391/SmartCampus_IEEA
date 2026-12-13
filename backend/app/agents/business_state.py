
"""Lecture de l'état métier d'un candidat pour le routeur agentique.

SA-62 : construit un snapshot à partir des modèles réellement disponibles.
Ce service ne modifie aucune donnée et n'appelle aucun LLM.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.router import DossierSnapshot, EtapeDossier
from app.models.utilisateur import (
    ProfilAcademique,
    Preinscription,
    RendezVous,
    Entretien,
)


class BusinessStateManager:
    """Construit l'état courant du dossier d'un candidat."""

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _valeur_manquante(valeur) -> bool:
        """Vérifie si une valeur est absente ou vide."""
        return valeur is None or (
            isinstance(valeur, str) and not valeur.strip()
        )

    @classmethod
    def _champs_manquants(
        cls,
        profil: ProfilAcademique | None,
    ) -> list[str]:
        """Identifie les champs obligatoires du profil manquants."""

        champs_obligatoires = [
            "niveau_scolaire",
            "section_bac",
            "moyenne",
            "matieres_preferees",
            "centres_interet",
            "objectif_professionnel",
            "contraintes",
        ]

        if profil is None:
            return champs_obligatoires.copy()

        manquants = []

        if cls._valeur_manquante(profil.niveau_scolaire):
            manquants.append("niveau_scolaire")

        if cls._valeur_manquante(profil.section_bac):
            manquants.append("section_bac")

        # Une moyenne égale à 0 est une valeur valide.
        if profil.moyenne is None:
            manquants.append("moyenne")

        if not profil.matieres_preferees:
            manquants.append("matieres_preferees")

        if not profil.centres_interet:
            manquants.append("centres_interet")

        if cls._valeur_manquante(profil.objectif_professionnel):
            manquants.append("objectif_professionnel")

        if cls._valeur_manquante(profil.contraintes):
            manquants.append("contraintes")

        return manquants

    def construire_snapshot(
        self,
        utilisateur_id: int,
    ) -> DossierSnapshot:
        """Construit un snapshot métier en lecture seule."""

        if utilisateur_id <= 0:
            raise ValueError("utilisateur_id doit être positif.")

        # 1. Récupération du profil académique.
        profil = self.db.execute(
            select(ProfilAcademique).where(
                ProfilAcademique.utilisateur_id == utilisateur_id
            )
        ).scalar_one_or_none()

        # 2. Récupération de la dernière préinscription.
        preinscription = self.db.execute(
            select(Preinscription)
            .where(
                Preinscription.utilisateur_id == utilisateur_id
            )
            .order_by(
                Preinscription.date_creation.desc(),
                Preinscription.id.desc(),
            )
            .limit(1)
        ).scalar_one_or_none()

        # 3. Récupération du dernier rendez-vous.
        rendez_vous = None
        entretien = None

        if preinscription is not None:
            rendez_vous = self.db.execute(
                select(RendezVous)
                .where(
                    RendezVous.preinscription_id == preinscription.id
                )
                .order_by(
                    RendezVous.date_heure.desc(),
                    RendezVous.id.desc(),
                )
                .limit(1)
            ).scalar_one_or_none()

        # 4. Récupération de l'entretien associé.
        if rendez_vous is not None:
            entretien = self.db.execute(
                select(Entretien).where(
                    Entretien.rendez_vous_id == rendez_vous.id
                )
            ).scalar_one_or_none()

        # 5. Identification des champs manquants.
        champs_manquants = self._champs_manquants(profil)

        # 6. Détermination de l'étape métier.
        if entretien is not None:
            etape = EtapeDossier.ENTRETIEN_REALISE

        elif (
            rendez_vous is not None
            and rendez_vous.statut == "realise"
        ):
            etape = EtapeDossier.ENTRETIEN_REALISE

        elif (
            rendez_vous is not None
            and rendez_vous.statut == "confirme"
        ):
            etape = EtapeDossier.RDV_CONFIRME

        elif (
            rendez_vous is not None
            and rendez_vous.statut == "propose"
        ):
            etape = EtapeDossier.RDV_PROPOSE

        elif preinscription is not None:
            if (
                preinscription.consentement
                and preinscription.statut != "brouillon"
            ):
                etape = EtapeDossier.PREINSCRIPTION_CONFIRMEE

            elif preinscription.statut == "brouillon":
                etape = EtapeDossier.PREINSCRIPTION_BROUILLON

            else:
                # La préinscription existe, mais sa confirmation
                # ne peut pas être établie.
                etape = EtapeDossier.FORMATION_CHOISIE

        elif champs_manquants:
            etape = EtapeDossier.PROFIL_INCOMPLET

        else:
            etape = EtapeDossier.PROFIL_OK

        # 7. Calcul de la dernière activité connue.
        dates = []

        if profil is not None and profil.date_maj is not None:
            dates.append(profil.date_maj)

        if (
            preinscription is not None
            and preinscription.date_creation is not None
        ):
            dates.append(preinscription.date_creation)

        if entretien is not None and entretien.date_creation is not None:
            dates.append(entretien.date_creation)

        derniere_activite = max(dates) if dates else None

        # 8. Construction du snapshot.
        return DossierSnapshot(
            etape=etape,
            champs_profil_manquants=champs_manquants,
            formation_choisie_id=(
                preinscription.formation_id
                if preinscription is not None
                else None
            ),
            preinscription_statut=(
                preinscription.statut
                if preinscription is not None
                else None
            ),
            # Aucun modèle QCM n'existe encore dans le backend.
            qcm_statut=None,
            rdv_statut=(
                rendez_vous.statut
                if rendez_vous is not None
                else None
            ),
            derniere_activite_utc=derniere_activite,
        )
