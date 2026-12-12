"""Contrat de sortie du service d'extraction (SA-44).

Le service ne dépend ni de la base de données ni de FastAPI : il prend un
fichier et renvoie un `DocumentExtrait`. SA-41/SA-42 (upload) l'appellent,
SA-45 (découpage + embeddings) consomme `DocumentExtrait.sections`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StatutExtraction(str, Enum):
    OK = "ok"            # texte complet et exploitable
    PARTIEL = "partiel"  # exploitable, mais avec au moins une alerte
    ECHEC = "echec"      # rien d'exploitable


class Severite(str, Enum):
    INFO = "info"      # à savoir, sans conséquence sur le statut
    ALERTE = "alerte"  # extraction incomplète ou douteuse -> statut PARTIEL


class CodeAvertissement(str, Enum):
    FICHIER_CORROMPU = "fichier_corrompu"
    FICHIER_CHIFFRE = "fichier_chiffre"
    FORMAT_NON_SUPPORTE = "format_non_supporte"
    FICHIER_VIDE = "fichier_vide"
    FICHIER_TROP_VOLUMINEUX = "fichier_trop_volumineux"
    SCAN_SANS_TEXTE = "scan_sans_texte"          # PDF image : OCR nécessaire
    PAGES_SANS_TEXTE = "pages_sans_texte"        # certaines pages seulement
    TEXTE_ILLISIBLE = "texte_illisible"          # encodage / police défectueux
    ELEMENTS_NON_EXTRAITS = "elements_non_extraits"  # zones de texte Word...
    EXTRACTION_TRONQUEE = "extraction_tronquee"  # trop de pages
    STRUCTURE_ABSENTE = "structure_absente"      # aucun titre détecté
    ARABE_A_VERIFIER = "arabe_a_verifier"        # ordre des lettres PDF arabe
    OCR_UTILISE = "ocr_utilise"                  # texte lu par OCR : à vérifier
    OCR_INDISPONIBLE = "ocr_indisponible"        # Tesseract non installé
    OCR_LANGUE_MANQUANTE = "ocr_langue_manquante"
    OCR_FAIBLE_CONFIANCE = "ocr_faible_confiance"
    ERREUR_INATTENDUE = "erreur_inattendue"
    FICHIER_INTROUVABLE = "fichier_introuvable"      # version importée sans fichier
    EMPREINTE_DIFFERENTE = "empreinte_differente"    # fichier modifié depuis l'import
    LIGNES_RECUPEREES = "lignes_recuperees"          # lignes oubliées par Tesseract, relues


@dataclass
class Avertissement:
    code: CodeAvertissement
    message: str
    severite: Severite = Severite.ALERTE
    pages: list[int] | None = None


@dataclass
class Section:
    """Un passage du document rattaché à son titre.

    `chemin` est le fil d'Ariane complet (ex. ["Licences", "Génie logiciel",
    "Débouchés"]) : utile pour contextualiser un chunk et citer la source.
    `niveau` vaut 0 pour le texte situé avant le premier titre.
    """
    titre: str | None
    niveau: int
    chemin: list[str]
    texte: str
    page_debut: int | None = None
    page_fin: int | None = None


@dataclass
class DocumentExtrait:
    nom_fichier: str
    format: str                       # "pdf" | "docx" | "inconnu"
    statut: StatutExtraction
    score_qualite: float = 0.0        # 0 (inutilisable) à 1 (parfait)
    nb_pages: int | None = None       # None pour DOCX (pagination non fiable)
    nb_caracteres: int = 0
    empreinte_sha256: str = ""        # même valeur que VersionDocument.empreinte
    duree_ms: int = 0
    sections: list[Section] = field(default_factory=list)
    avertissements: list[Avertissement] = field(default_factory=list)
    metadonnees: dict[str, Any] = field(default_factory=dict)

    @property
    def est_exploitable(self) -> bool:
        return self.statut != StatutExtraction.ECHEC

    @property
    def alertes(self) -> list[Avertissement]:
        return [a for a in self.avertissements if a.severite == Severite.ALERTE]

    @property
    def texte_complet(self) -> str:
        return "\n\n".join(s.texte for s in self.sections)

    def en_markdown(self) -> str:
        """Texte avec les titres sous forme `#`, `##`... (lecture / debug).
        Les titres sans texte propre (présents seulement dans les `chemin`)
        sont réaffichés pour que la hiérarchie reste lisible."""
        morceaux: list[str] = []
        affiches: set[tuple[str, ...]] = set()
        for s in self.sections:
            for i, titre in enumerate(s.chemin):
                prefixe = tuple(s.chemin[: i + 1])
                if prefixe in affiches:
                    continue
                affiches.add(prefixe)
                niveau = max(1, s.niveau - (len(s.chemin) - 1 - i))
                morceaux.append(f"{'#' * niveau} {titre}")
            morceaux.append(s.texte)
        return "\n\n".join(morceaux)

    def to_dict(self) -> dict[str, Any]:
        return _vers_json(self)


def _vers_json(valeur: Any) -> Any:
    if isinstance(valeur, Enum):
        return valeur.value
    if hasattr(valeur, "__dataclass_fields__"):
        return {k: _vers_json(getattr(valeur, k)) for k in valeur.__dataclass_fields__}
    if isinstance(valeur, (list, tuple)):
        return [_vers_json(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _vers_json(v) for k, v in valeur.items()}
    return valeur


# --------------------------------------------------------------------------
# Structures internes (entre extracteurs et contrôle qualité)
# --------------------------------------------------------------------------

class ExtractionImpossible(Exception):
    """Levée par un extracteur quand le fichier ne peut pas être lu du tout."""

    def __init__(self, code: CodeAvertissement, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ExtractionBrute:
    sections: list[Section] = field(default_factory=list)
    nb_pages: int | None = None
    nb_pages_analysees: int | None = None
    metadonnees: dict[str, Any] = field(default_factory=dict)
    avertissements: list[Avertissement] = field(default_factory=list)
    nb_titres: int = 0
    pages_image_sans_texte: list[int] = field(default_factory=list)
    pages_illisibles: list[int] = field(default_factory=list)
    tronque: bool = False
    pages_ocr: list[int] = field(default_factory=list)
    ocr_confiances: list[float] = field(default_factory=list)
    ocr_langues: str = ""
    pages_lignes_recuperees: list[int] = field(default_factory=list)

@dataclass(frozen=True)
class ConfigExtraction:
    taille_max_octets: int = 25 * 1024 * 1024
    pages_max: int = 300
    caracteres_min: int = 30            # en dessous : document considéré vide
    seuil_page_sans_texte: int = 10     # caractères
    couverture_image_min: float = 0.4   # part de la page couverte par une image
    seuil_illisible_page: float = 0.05  # part de caractères illisibles
    ratio_titre_taille: float = 1.15    # taille titre / taille du corps (PDF)
    niveaux_max: int = 4
    longueur_max_titre: int = 150
        # OCR (pages images). Tesseract doit être installé ; sinon les pages sont signalées.
    ocr_active: bool = True
    # l'ordre compte : avec "fra+eng+ara", Tesseract lit des mots arabes en lettres
    # latines (« drole VI ») ; "fra+ara+eng" lit bien l'arabe ET le français
    ocr_langues: str = "fra+ara+eng"
    ocr_dpi: int = 300                  # 300 : recommandé par Tesseract (200 lisait mal l'arabe)
    ocr_confiance_min: int = 30         # mots moins fiables ignorés (0-100)
    ocr_confiance_alerte: float = 60.0  # confiance moyenne sous laquelle on alerte
    ocr_pages_max: int = 40
    ocr_timeout_s: int = 120            # par page