"""Contrôle qualité : statut, score et avertissements d'une extraction."""
from __future__ import annotations

from app.services.extraction.models import (
    Avertissement, CodeAvertissement, ConfigExtraction, ExtractionBrute,
    Severite, StatutExtraction,
)
from app.services.extraction.text_utils import proportion_scripts


def evaluer(
    brut: ExtractionBrute, format_: str, config: ConfigExtraction
) -> tuple[StatutExtraction, float, list[Avertissement], int]:
    """Retourne (statut, score 0-1, avertissements, nb_caractères)."""
    avertissements = list(brut.avertissements)
    nb_car = sum(len(s.texte) + len(s.titre or "") for s in brut.sections)
    n = brut.nb_pages_analysees or 0
    sans_texte = brut.pages_image_sans_texte
    illisibles = brut.pages_illisibles
    echec = False

    if nb_car < config.caracteres_min:
        echec = True
        if sans_texte:
            avertissements.append(Avertissement(
                CodeAvertissement.SCAN_SANS_TEXTE,
                "Le PDF ne contient que des images (document scanné) : aucun texte "
                "n'a pu être extrait. Une reconnaissance de caractères (OCR) est nécessaire.",
                Severite.ALERTE, list(sans_texte),
            ))
        elif illisibles:
            avertissements.append(Avertissement(
                CodeAvertissement.TEXTE_ILLISIBLE,
                "Le texte du document est illisible (polices ou encodage défectueux).",
                Severite.ALERTE, list(illisibles),
            ))
        else:
            avertissements.append(Avertissement(
                CodeAvertissement.FICHIER_VIDE,
                "Le document ne contient aucun texte exploitable.",
                Severite.ALERTE,
            ))
    else:
        if sans_texte:
            avertissements.append(Avertissement(
                CodeAvertissement.PAGES_SANS_TEXTE,
                f"{len(sans_texte)} page(s) ne contiennent que des images : leur contenu "
                "n'est pas extrait (OCR nécessaire).",
                Severite.ALERTE, list(sans_texte),
            ))
        if illisibles:
            avertissements.append(Avertissement(
                CodeAvertissement.TEXTE_ILLISIBLE,
                f"{len(illisibles)} page(s) ont un texte illisible ou n'ont pas pu être lues.",
                Severite.ALERTE, list(illisibles),
            ))
        if brut.pages_ocr:
            conf = round(sum(brut.ocr_confiances) / len(brut.ocr_confiances), 1)
            brut.metadonnees["ocr"] = {
                "pages": list(brut.pages_ocr), "confiance_moyenne": conf,
                "langues": brut.ocr_langues,
            }
            avertissements.append(Avertissement(
                CodeAvertissement.OCR_UTILISE,
                f"{len(brut.pages_ocr)} page(s) lues par OCR (confiance moyenne {conf} %) : "
                "le texte peut contenir des erreurs.",
                Severite.INFO, list(brut.pages_ocr),
            ))
            if conf < config.ocr_confiance_alerte:
                avertissements.append(Avertissement(
                    CodeAvertissement.OCR_FAIBLE_CONFIANCE,
                    f"La reconnaissance de caractères est peu fiable (confiance moyenne "
                    f"{conf} %) : vérifiez le texte.",
                    Severite.ALERTE, list(brut.pages_ocr),
                ))
        if brut.nb_titres == 0:
            avertissements.append(Avertissement(
                CodeAvertissement.STRUCTURE_ABSENTE,
                "Aucun titre détecté : le texte est conservé sans découpage en sections.",
                Severite.INFO,
            ))
        if format_ == "pdf":
            scripts = proportion_scripts(" ".join(s.texte for s in brut.sections))
            brut.metadonnees["scripts"] = scripts
            if scripts["arabe"] >= 0.05:
                avertissements.append(Avertissement(
                    CodeAvertissement.ARABE_A_VERIFIER,
                    "Le PDF contient de l'arabe : l'ordre des lettres et des mots "
                    "extraits depuis un PDF n'est pas garanti, vérifiez un échantillon.",
                    Severite.INFO,
                ))

    if echec:
        return StatutExtraction.ECHEC, 0.0, avertissements, nb_car

    score = 1.0
    if n:
        score -= len(sans_texte) / n
        score -= len(illisibles) / n
    if n and brut.pages_ocr:
        conf = sum(brut.ocr_confiances) / len(brut.ocr_confiances) / 100
        score -= len(brut.pages_ocr) / n * (1 - conf)
    if any(a.code == CodeAvertissement.ELEMENTS_NON_EXTRAITS for a in avertissements):
        score -= 0.15
    if brut.tronque:
        score -= 0.2
    if brut.pages_lignes_recuperees:
        avertissements.append(Avertissement(
            CodeAvertissement.LIGNES_RECUPEREES,
            "Des lignes oubliées par Tesseract ont été relues une par une : "
            "vérifiez l'ordre du texte sur ces pages.",
            Severite.INFO, list(brut.pages_lignes_recuperees),
            ))    
    if brut.nb_titres == 0:
        score -= 0.1
    score = round(max(0.0, min(1.0, score)), 2)

    alerte = any(a.severite == Severite.ALERTE for a in avertissements)
    return (StatutExtraction.PARTIEL if alerte else StatutExtraction.OK), score, avertissements, nb_car
