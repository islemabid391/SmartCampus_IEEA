"""Construction des sections à partir d'une suite de titres et de blocs de texte."""
from __future__ import annotations

from dataclasses import dataclass

from app.services.extraction.models import Section
from app.services.extraction.text_utils import joindre_lignes


@dataclass
class _Bloc:
    type: str          # "p" (paragraphe), "li" (puce / numéro), "table"
    texte: str
    page_debut: int | None
    page_fin: int | None


class ConstructeurSections:
    """Accumule titres et blocs, puis produit la liste de `Section`.

    Seules les sections qui contiennent du texte sont émises ; un titre sans
    texte (ex. « Licences » juste suivi de « Génie logiciel ») reste présent
    dans le `chemin` de ses sous-sections.
    """

    def __init__(self) -> None:
        self._pile: list[tuple[int, str]] = []
        self.sections: list[Section] = []
        self.nb_titres = 0
        self._ouvrir(None, 0, [], None)

    # -- API publique -----------------------------------------------------
    def ajouter_titre(self, titre: str, niveau: int, page: int | None = None) -> None:
        titre = " ".join(titre.split())
        if not titre:
            return
        if self._titre and not self._blocs and niveau <= self._niveau:
            # titre sans texte ni sous-titre : il n'apparaîtrait dans aucun `chemin`,
            # on le garde comme une section (souvent une ligne OCR prise pour un titre)
            self._blocs.append(_Bloc("p", self._titre, self._page_debut, self._page_fin))
        self._fermer()
        while self._pile and self._pile[-1][0] >= niveau:
            self._pile.pop()
        self._pile.append((niveau, titre))
        self.nb_titres += 1
        self._ouvrir(titre, niveau, [t for _, t in self._pile], page)

    def ajouter_texte(
        self, texte: str, type_bloc: str = "p", page: int | None = None,
        continuer: bool = False,
    ) -> None:
        texte = texte.strip()
        if not texte:
            return
        dernier = self._blocs[-1] if self._blocs else None
        if (
            continuer and type_bloc == "p" and dernier is not None
            and dernier.type in ("p", "li")
        ):
            dernier.texte = joindre_lignes(dernier.texte, texte)
            if page is not None:
                dernier.page_fin = page
        else:
            self._blocs.append(_Bloc(type_bloc, texte, page, page))
        if page is not None:
            if self._page_debut is None:
                self._page_debut = page
            self._page_fin = page

    def terminer(self) -> list[Section]:
        if self._titre and not self._blocs:      # dernier titre sans texte : ne pas le perdre
            self._blocs.append(_Bloc("p", self._titre, self._page_debut, self._page_fin))
        self._fermer()
        return self.sections

    @property
    def dernier_bloc_type(self) -> str | None:
        return self._blocs[-1].type if self._blocs else None

    # -- interne ----------------------------------------------------------
    def _ouvrir(self, titre, niveau, chemin, page) -> None:
        self._titre, self._niveau, self._chemin = titre, niveau, chemin
        self._blocs: list[_Bloc] = []
        self._page_debut = page
        self._page_fin = page

    def _fermer(self) -> None:
        if not self._blocs:
            return
        morceaux: list[str] = []
        precedent: str | None = None
        for b in self._blocs:
            if morceaux:
                morceaux.append("\n" if precedent == "li" and b.type == "li" else "\n\n")
            morceaux.append(b.texte)
            precedent = b.type
        self.sections.append(Section(
            titre=self._titre, niveau=self._niveau, chemin=list(self._chemin),
            texte="".join(morceaux), page_debut=self._page_debut, page_fin=self._page_fin,
        ))
