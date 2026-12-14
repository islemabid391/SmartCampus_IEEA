"""RAG correctif : évaluer la pertinence des passages retrouvés (architecture, §5.5 et §7).

Fonctions pures, sans base ni LLM. Le chat les utilise pour décider s'il faut corriger
la recherche (reformulation, puis escalade en boucle ReAct vers le catalogue officiel)
avant de répondre, au lieu de s'appuyer sur des passages sans rapport.

Seuil par défaut : 0,45, d'après l'évaluation SA-58 (entre 0,40 et 0,50, presque aucune
bonne source perdue et jusqu'à 58 % des questions sans réponse écartées).
"""

from dataclasses import dataclass

from app.services.recherche_service import PassageTrouve


@dataclass(frozen=True)
class EvaluationRAG:
    """Verdict sur les passages retrouvés pour une question."""

    suffisant: bool
    meilleur_score: float | None
    nb_passages: int
    nb_pertinents: int
    seuil: float

    def journal(self) -> dict:
        return {
            "suffisant": self.suffisant,
            "meilleur_score": None if self.meilleur_score is None else round(self.meilleur_score, 3),
            "nb_passages": self.nb_passages,
            "nb_pertinents": self.nb_pertinents,
            "seuil": self.seuil,
        }


def evaluer_passages(passages: list[PassageTrouve], seuil: float) -> EvaluationRAG:
    """Suffisant si au moins un passage atteint le seuil de similarité."""
    if not 0 <= seuil <= 1:
        raise ValueError("Le seuil doit être compris entre 0 et 1.")
    scores = [p.score for p in passages]
    pertinents = [s for s in scores if s >= seuil]
    return EvaluationRAG(
        suffisant=bool(pertinents),
        meilleur_score=max(scores) if scores else None,
        nb_passages=len(scores),
        nb_pertinents=len(pertinents),
        seuil=seuil,
    )


def reformulation_utile(question: str, reformulation: str | None) -> bool:
    """Vrai si le classificateur a proposé une reformulation différente de la question."""
    if not reformulation or not reformulation.strip():
        return False
    simplifier = lambda t: " ".join(t.lower().split())  # noqa: E731
    return simplifier(reformulation) != simplifier(question)