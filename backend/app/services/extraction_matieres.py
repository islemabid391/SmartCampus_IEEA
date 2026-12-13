"""Extraction, nettoyage, dédoublonnage et validation anti-hallucination des matières (SA-70)."""

from decimal import Decimal, InvalidOperation
import json
import re
import unicodedata

PROMPT_EXTRACTION = """Tu es un assistant spécialisé dans l'extraction structurée de matières académiques
depuis un relevé de notes ou un programme d'études (PDF ou DOCX).

Extrais uniquement les matières explicitement présentes dans le texte fourni. N'invente jamais de matière,
de crédit ECTS, de volume horaire ou de note absente du texte.

Réponds UNIQUEMENT avec un objet JSON valide de la forme :
{
  "matieres": [
    {
      "intitule": "Nom exact de la matière",
      "description": "Brève description si présente, sinon null",
      "credits": 6.0,
      "volume_horaire": 48.0,
      "note": 14.5
    }
  ]
}

Règles :
- Utilise null si une valeur numérique n'est pas indiquée.
- "credits" : nombre de crédits ECTS (>= 0).
- "volume_horaire" : volume horaire en heures (>= 0).
- "note" : note sur 20 (entre 0 et 20).
"""


def _normaliser_texte(texte: str) -> str:
    normalise = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(ch for ch in normalise if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sans_accents).strip().lower()


def _extraire_json_depuis_texte(reponse_llm: str) -> dict | list | None:
    """Retrouve un objet ou tableau JSON même entouré de texte ou d'un bloc ```json."""
    if not reponse_llm or not reponse_llm.strip():
        return None

    brut = reponse_llm.strip()
    bloc_match = re.search(r"```(?:json)?\s*(.*?)\s*```", brut, flags=re.DOTALL | re.IGNORECASE)
    candidats = []
    if bloc_match:
        candidats.append(bloc_match.group(1).strip())
    candidats.append(brut)

    for candidat in candidats:
        try:
            return json.loads(candidat)
        except json.JSONDecodeError:
            pass

        # Cherche le premier '{...}' ou '[...]' équilibré
        for debut_ch, fin_ch in (("{", "}"), ("[", "]")):
            start = candidat.find(debut_ch)
            while start != -1:
                profondeur = 0
                dans_chaine = False
                echappe = False
                for idx in range(start, len(candidat)):
                    ch = candidat[idx]
                    if echappe:
                        echappe = False
                        continue
                    if ch == "\\":
                        echappe = True
                        continue
                    if ch == '"':
                        dans_chaine = not dans_chaine
                        continue
                    if dans_chaine:
                        continue
                    if ch == debut_ch:
                        profondeur += 1
                    elif ch == fin_ch:
                        profondeur -= 1
                        if profondeur == 0:
                            morceau = candidat[start : idx + 1]
                            try:
                                return json.loads(morceau)
                            except json.JSONDecodeError:
                                break
                start = candidat.find(debut_ch, start + 1)

    return None


def _nettoyer_decimal(
    valeur,
    min_val: Decimal,
    max_val: Decimal | None = None,
) -> Decimal | None:
    if valeur is None or isinstance(valeur, bool):
        return None

    if isinstance(valeur, (int, float, Decimal)):
        dec = Decimal(str(valeur))
    elif isinstance(valeur, str):
        nettoye = valeur.strip().replace(",", ".")
        m = re.search(r"-?\d+(?:\.\d+)?", nettoye)
        if not m:
            return None
        try:
            dec = Decimal(m.group(0))
        except InvalidOperation:
            return None
    else:
        return None

    if not dec.is_finite() or dec < min_val:
        return None
    if max_val is not None and dec > max_val:
        return None
    return dec


def _intitule_present_dans_source(intitule: str, texte_source_norm: str) -> bool:
    intitule_norm = _normaliser_texte(intitule)
    if not intitule_norm or not texte_source_norm:
        return False

    if intitule_norm in texte_source_norm:
        return True

    mots = [m for m in re.findall(r"[a-z0-9]{2,}", intitule_norm)]
    if not mots:
        return False
    mots_trouves = sum(1 for mot in mots if re.search(rf"\b{re.escape(mot)}\b", texte_source_norm))
    return (mots_trouves / len(mots)) >= 0.75


def valider_matieres(reponse_llm: str, texte_source: str) -> list[dict]:
    """Valide, nettoie, dédoublonne et cote la confiance des matières extraites par le LLM."""
    parsed = _extraire_json_depuis_texte(reponse_llm)
    if isinstance(parsed, dict):
        items = parsed.get("matieres") or parsed.get("items") or []
    elif isinstance(parsed, list):
        items = parsed
    else:
        items = []

    texte_source_norm = _normaliser_texte(texte_source)
    resultat: list[dict] = []
    index_par_intitule: dict[str, int] = {}

    for item in items:
        if not isinstance(item, dict):
            continue

        intitule_brut = item.get("intitule") or item.get("nom") or item.get("titre")
        if not isinstance(intitule_brut, str):
            continue
        intitule = re.sub(r"\s+", " ", intitule_brut).strip()[:255]
        if len(intitule) < 2:
            continue

        credits = _nettoyer_decimal(
            item.get("credits") if "credits" in item else item.get("ects"),
            min_val=Decimal("0"),
            max_val=Decimal("60"),
        )
        volume_horaire = _nettoyer_decimal(
            item.get("volume_horaire") if "volume_horaire" in item else item.get("heures"),
            min_val=Decimal("0"),
            max_val=Decimal("1000"),
        )
        note = _nettoyer_decimal(
            item.get("note"),
            min_val=Decimal("0"),
            max_val=Decimal("20"),
        )

        desc_brut = item.get("description")
        description = (
            re.sub(r"\s+", " ", desc_brut).strip()
            if isinstance(desc_brut, str) and desc_brut.strip()
            else None
        )

        cle_intitule = _normaliser_texte(intitule)
        if cle_intitule in index_par_intitule:
            existant = resultat[index_par_intitule[cle_intitule]]
            if existant["description"] is None and description is not None:
                existant["description"] = description
            if existant["credits"] is None and credits is not None:
                existant["credits"] = credits
            if existant["volume_horaire"] is None and volume_horaire is not None:
                existant["volume_horaire"] = volume_horaire
            if existant["note"] is None and note is not None:
                existant["note"] = note
            continue

        trouvee_dans_source = _intitule_present_dans_source(intitule, texte_source_norm)
        confiance = "haute" if trouvee_dans_source else "faible"

        index_par_intitule[cle_intitule] = len(resultat)
        resultat.append(
            {
                "intitule": intitule,
                "description": description,
                "credits": credits,
                "volume_horaire": volume_horaire,
                "note": note,
                "confiance": confiance,
            }
        )

    return resultat

