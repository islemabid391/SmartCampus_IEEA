"""Outils métier et sources autorisés pour l'agent (SA-67).

- Les OUTILS sont ceux, prédéfinis, du registre (`app/agents/tools/builtin.py`) : on ne peut
  qu'activer ou désactiver un outil existant, jamais en ajouter un depuis l'API.
- Les SOURCES sont les origines des informations que l'agent peut citer :
  le catalogue officiel (formations, conditions, tarifs) et chaque type de document publié.
- Un outil qui lit une source désactivée est désactivé avec elle.
- Sans configuration enregistrée, tout est autorisé (comportement d'origine).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy.orm import Session

from app.agents.tools.builtin import construire_registre
from app.models.configuration_agent import ConfigurationAgent
from app.models.utilisateur import Utilisateur
from app.services.audit_service import journaliser

SOURCE_CATALOGUE = "catalogue_officiel"
PREFIXE_DOCUMENTS = "documents_"
SOURCE_SITE_OFFICIEL = "site_officiel"

SOURCES: dict[str, str] = {
    SOURCE_CATALOGUE: "Catalogue officiel publié : formations, spécialités, passerelles, conditions et tarifs",
    "documents_brochure": "Documents officiels publiés : brochures",
    "documents_faq": "Documents officiels publiés : FAQ",
    "documents_reglement": "Documents officiels publiés : règlements",
    "documents_tarifs": "Documents officiels publiés : grilles tarifaires",
    "documents_autre": "Documents officiels publiés : autres documents",\
    SOURCE_SITE_OFFICIEL: "Sites officiels des établissements : vérification de fraîcheur des tarifs",
}

# Source lue par chaque outil (None : l'outil ne lit que la conversation en cours).
SOURCE_DES_OUTILS: dict[str, str | None] = {
    "lister_formations": SOURCE_CATALOGUE,
    "consulter_formation": SOURCE_CATALOGUE,
    "consulter_conditions_admission": SOURCE_CATALOGUE,
    "consulter_tarifs": SOURCE_CATALOGUE,
    "consulter_passerelles": SOURCE_CATALOGUE,
    "recommander_formations": SOURCE_CATALOGUE,
    "lire_etat_dossier": None,
    # SA-76 : préparation de démarches, sur les données du candidat connecté (pas de source publique)
    "preparer_preinscription": None,
    "preparer_rendez_vous": None,
}


class ConfigurationInvalide(ValueError):
    """Nom d'outil ou de source inconnu."""


def outils_predefinis() -> dict[str, object]:
    """Outils du registre, par nom (la seule liste possible)."""
    registre = construire_registre()
    return {nom: registre.get(nom) for nom in registre.noms()}


@dataclass(frozen=True)
class Configuration:
    outils: frozenset[str]
    sources: frozenset[str]
    date_maj: datetime | None = None
    maj_par_id: int | None = None
    personnalisee: bool = False

    @property
    def outils_effectifs(self) -> frozenset[str]:
        """Outils autorisés dont la source est aussi autorisée."""
        return frozenset(
            nom for nom in self.outils
            if SOURCE_DES_OUTILS.get(nom) is None or SOURCE_DES_OUTILS[nom] in self.sources
        )
    @property
    def site_officiel_autorise(self) -> bool:
        return SOURCE_SITE_OFFICIEL in self.sources
    @property
    def catalogue_autorise(self) -> bool:
        return SOURCE_CATALOGUE in self.sources

    @property
    def types_documents(self) -> list[str]:
        """Types de documents que la recherche RAG peut renvoyer."""
        return sorted(s.removeprefix(PREFIXE_DOCUMENTS) for s in self.sources if s.startswith(PREFIXE_DOCUMENTS))


def configuration_par_defaut() -> Configuration:
    return Configuration(frozenset(outils_predefinis()), frozenset(SOURCES))


def lire_configuration(db: Session) -> Configuration:
    if not isinstance(db, Session):          # objet factice des tests unitaires : aucune base
        return configuration_par_defaut()
    ligne = db.get(ConfigurationAgent, 1)
    if ligne is None:
        return configuration_par_defaut()
    connus_outils, connues_sources = set(outils_predefinis()), set(SOURCES)
    return Configuration(
        # un outil supprimé du code depuis l'enregistrement est simplement ignoré
        frozenset(ligne.outils_autorises) & connus_outils,
        frozenset(ligne.sources_autorisees) & connues_sources,
        ligne.date_maj,
        ligne.maj_par_id,
        personnalisee=True,
    )


def _valider(noms: list[str], connus: set[str], quoi: str) -> list[str]:
    inconnus = sorted(set(noms) - connus)
    if inconnus:
        raise ConfigurationInvalide(f"{quoi} inconnu(s) : {', '.join(inconnus)}. Valeurs possibles : "
                                    f"{', '.join(sorted(connus))}.")
    return sorted(set(noms))


def modifier_configuration(db: Session, utilisateur: Utilisateur, outils: list[str],
                           sources: list[str]) -> Configuration:
    """Enregistre la configuration (remplace la précédente) et la journalise."""
    outils = _valider(outils, set(outils_predefinis()), "Outil(s)")
    sources = _valider(sources, set(SOURCES), "Source(s)")
    avant = lire_configuration(db)

    ligne = db.get(ConfigurationAgent, 1) or ConfigurationAgent(id=1)
    ligne.outils_autorises = outils
    ligne.sources_autorisees = sources
    ligne.maj_par_id = utilisateur.id
    db.add(ligne)
    db.flush()
    journaliser(
        db, trace_id=uuid4().hex, evenement="configuration_agent", statut="modifiee",
        utilisateur_id=utilisateur.id,
        details={
            "outils_desactives": sorted(set(outils_predefinis()) - set(outils)),
            "sources_desactivees": sorted(set(SOURCES) - set(sources)),
            "outils_retires": sorted(avant.outils - set(outils)),
            "sources_retirees": sorted(avant.sources - set(sources)),
        },
    )
    db.commit()
    db.refresh(ligne)
    return lire_configuration(db)


def reinitialiser_configuration(db: Session, utilisateur: Utilisateur) -> Configuration:
    """Retour à la configuration d'origine : tous les outils et toutes les sources."""
    defaut = configuration_par_defaut()
    return modifier_configuration(db, utilisateur, list(defaut.outils), list(defaut.sources))


def decrire(configuration: Configuration) -> dict:
    """Configuration lisible par le Dashboard responsable."""
    outils = []
    for nom, spec in outils_predefinis().items():
        source = SOURCE_DES_OUTILS.get(nom)
        outils.append({
            "nom": nom,
            "description": spec.description,
            "niveau": int(spec.niveau),
            "workflows": sorted(spec.workflows),
            "source": source,
            "autorise": nom in configuration.outils,
            "actif": nom in configuration.outils_effectifs,   # faux si sa source est désactivée
        })
    sources = [
        {"code": code, "libelle": libelle, "autorisee": code in configuration.sources}
        for code, libelle in SOURCES.items()
    ]
    return {
        "outils": outils,
        "sources": sources,
        "personnalisee": configuration.personnalisee,
        "date_maj": configuration.date_maj,
        "maj_par_id": configuration.maj_par_id,
    }