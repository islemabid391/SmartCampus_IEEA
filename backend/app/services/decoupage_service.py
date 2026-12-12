"""Découpage d'un document extrait (SA-44) en passages cohérents pour le RAG (SA-45).

Règles :
- un passage ne mélange jamais deux grandes parties du document (titre de 1er niveau) ;
- on coupe d'abord entre paragraphes, puis entre phrases, et en dernier recours entre mots :
  une phrase n'est jamais coupée en deux si elle tient dans un passage ;
- deux passages voisins d'une même section se chevauchent d'une ou deux phrases,
  pour qu'une information à cheval sur la coupure reste trouvable ;
- une section trop courte (un titre et une ligne) est collée à la suivante de la même partie ;
- chaque passage garde son fil d'Ariane (titres) et ses pages : c'est sa source.
"""
import re
from dataclasses import dataclass, field

from app.services.extraction import DocumentExtrait


@dataclass(frozen=True)
class ConfigDecoupage:
    taille_cible: int = 900        # caractères (environ 200 à 250 tokens) : bon compromis précision / contexte
    taille_max: int = 1400         # jamais dépassée
    chevauchement: int = 200       # caractères repris du passage précédent (phrases entières)
    taille_min: int = 250          # en dessous, la section est collée à la suivante
    taille_micro: int = 20         # SA-58 : fragment plus court et sans chiffre (ex. « Master » lu sur une
                                   # page de garde) : écarté, car il fausse la recherche sans rien apporter


@dataclass
class Passage:
    ordre: int
    texte: str
    chemin: list[str] = field(default_factory=list)   # ex. ["Admission", "Licence"]
    page_debut: int | None = None
    page_fin: int | None = None

    @property
    def nb_caracteres(self) -> int:
        return len(self.texte)

    def texte_a_vectoriser(self, titre_document: str | None = None) -> str:
        """Texte envoyé au modèle d'embedding : le titre du document et des sections
        en tête (le passage seul ne dit pas toujours de quoi il parle)."""
        entete = [t for t in [titre_document, " > ".join(self.chemin)] if t]
        return "\n".join(entete + [self.texte]) if entete else self.texte


_FIN_DE_PHRASE = re.compile(r"(?<=[.!?؟…])\s+")


def _unites(texte: str, taille_max: int) -> list[str]:
    """Paragraphes, ou phrases d'un paragraphe trop long, ou groupes de mots d'une phrase trop longue."""
    unites: list[str] = []
    for paragraphe in re.split(r"\n\s*\n", texte):
        paragraphe = paragraphe.strip()
        if not paragraphe:
            continue
        if len(paragraphe) <= taille_max:
            unites.append(paragraphe)
            continue
        for phrase in _FIN_DE_PHRASE.split(paragraphe):
            phrase = phrase.strip()
            if len(phrase) <= taille_max:
                if phrase:
                    unites.append(phrase)
                continue
            morceau = ""
            for mot in phrase.split():
                if morceau and len(morceau) + 1 + len(mot) > taille_max:
                    unites.append(morceau)
                    morceau = ""
                morceau = f"{morceau} {mot}" if morceau else mot[:taille_max]
            if morceau:
                unites.append(morceau)
    return unites


def _phrases_de_fin(texte: str, taille: int) -> str:
    """Dernières phrases entières de `texte` tenant dans `taille` caractères (chevauchement)."""
    repris: list[str] = []
    for phrase in reversed(_FIN_DE_PHRASE.split(texte.split("\n\n")[-1])):
        if sum(len(p) + 1 for p in repris) + len(phrase) > taille:
            break
        repris.insert(0, phrase)
    return " ".join(repris)


def _regrouper(unites: list[str], config: ConfigDecoupage) -> list[str]:
    morceaux: list[str] = []
    courant = ""
    for unite in unites:
        if courant and len(courant) + 2 + len(unite) > config.taille_cible:
            morceaux.append(courant)
            reprise = _phrases_de_fin(courant, config.chevauchement)
            # pas de reprise si elle recopie tout le passage ou fait dépasser la taille max
            ok = reprise and reprise != courant and len(reprise) + 2 + len(unite) <= config.taille_max
            courant = reprise if ok else ""
        courant = f"{courant}\n\n{unite}" if courant else unite
    if courant:
        morceaux.append(courant)
    return morceaux


def _prefixe_commun(a: list[str], b: list[str]) -> list[str]:
    commun: list[str] = []
    for x, y in zip(a, b):
        if x != y:
            break
        commun.append(x)
    return commun


def _pages(a: int | None, b: int | None, choix) -> int | None:
    valeurs = [p for p in (a, b) if p is not None]
    return choix(valeurs) if valeurs else None


def decouper_document(document: DocumentExtrait, config: ConfigDecoupage | None = None) -> list[Passage]:
    config = config or ConfigDecoupage()
    passages: list[Passage] = []
    a_coller: Passage | None = None      # section trop courte, collée en tête de la suivante

    for section in document.sections:
        texte = section.texte.strip()
        if not texte:
            continue
        unites = _unites(texte, config.taille_max)
        debut = section.page_debut
        if a_coller is not None:
            if a_coller.chemin[:1] == section.chemin[:1]:          # même grande partie
                # les titres propres à la petite section passent dans son texte
                titres = a_coller.chemin[len(_prefixe_commun(a_coller.chemin, section.chemin)):]
                entete = " > ".join(titres)
                unites.insert(0, f"{entete}\n{a_coller.texte}" if entete else a_coller.texte)
                debut = _pages(a_coller.page_debut, debut, min)
            else:
                passages.append(a_coller)
            a_coller = None

        morceaux = _regrouper(unites, config)
        for i, morceau in enumerate(morceaux):
            passage = Passage(0, morceau, list(section.chemin),
                              debut if i == 0 else section.page_debut,
                              _pages(section.page_fin, section.page_debut, max))
            if len(morceaux) == 1 and len(morceau) < config.taille_min:
                a_coller = passage
            else:
                passages.append(passage)
    if a_coller is not None:                   # dernière section, trop courte : collée à la précédente
        precedent = passages[-1] if passages else None
        if (precedent is not None and precedent.chemin[:1] == a_coller.chemin[:1]
                and precedent.nb_caracteres + 2 + a_coller.nb_caracteres <= config.taille_max):
            titres = a_coller.chemin[len(_prefixe_commun(precedent.chemin, a_coller.chemin)):]
            entete = " > ".join(titres)
            precedent.texte += "\n\n" + (f"{entete}\n{a_coller.texte}" if entete else a_coller.texte)
            precedent.page_fin = _pages(precedent.page_fin, a_coller.page_fin, max)
        else:
            passages.append(a_coller)

    # SA-58 : les fragments minuscules sans chiffre (bruit d'OCR, titres de page de garde) sont écartés,
    # sauf s'il ne reste rien d'autre dans le document
    utiles = [p for p in passages if len(p.texte) >= config.taille_micro or any(c.isdigit() for c in p.texte)]
    if utiles:
        passages = utiles

    # un même texte en double (ex. ligne prise pour un titre puis recopiée) n'apporte rien
    uniques: list[Passage] = []
    vus: set[str] = set()
    for p in passages:
        cle = " ".join(p.texte.split()).casefold()
        if cle in vus:
            continue
        vus.add(cle)
        p.ordre = len(uniques)
        uniques.append(p)
    return uniques