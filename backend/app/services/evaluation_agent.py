"""Évaluation de l'agent (architecture révision 3, plan §17, étape 7).

Deux mesures, sans appel au LLM :
1. routage : le router niveau 2 (mode direct ou ReAct) sur un jeu de questions annotées
   (français, tunisien, arabizi, mélange) ;
2. journal : ce que l'agent a réellement fait en utilisation (boucles ReAct, RAG correctif,
   vérifications de fraîcheur, veille), à partir de `journal_action`.
"""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.decision import decider_execution
from app.agents.router import RouteDecision, WorkflowId
from app.models.journal_action import JournalAction


# ----------------------------------------------------------------------------- routage

@dataclass(frozen=True)
class ResultatRoutage:
    id: str
    langue: str
    workflow: str
    question: str
    besoins_attendus: tuple[str, ...]
    besoins_obtenus: tuple[str, ...]
    mode_attendu: str
    mode_obtenu: str

    @property
    def mode_ok(self) -> bool:
        return self.mode_attendu == self.mode_obtenu

    @property
    def besoins_ok(self) -> bool:
        return self.besoins_attendus == self.besoins_obtenus


def charger_questions(chemin: str | Path) -> list[dict]:
    donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    questions = donnees["questions"]
    ids = [q["id"] for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Identifiants de questions en double.")
    for q in questions:
        WorkflowId(q["workflow"])                       # workflow connu
        if q["mode"] not in ("direct", "react"):
            raise ValueError(f"{q['id']} : mode inconnu {q['mode']!r}.")
    return questions


def evaluer_routage(questions: list[dict], detecteur=None) -> list[ResultatRoutage]:
    """detecteur : DetecteurBesoins (mots-clés + LLM en secours) ; None = mots-clés seulement."""
    resultats = []
    for q in questions:
        workflow = WorkflowId(q["workflow"])
        besoins = detecteur.detecter(q["question"], workflow).besoins if detecteur else None
        decision = decider_execution(RouteDecision(workflow, "evaluation"), q["question"], besoins=besoins).mode
        resultats.append(ResultatRoutage(
            id=q["id"], langue=q["langue"], workflow=q["workflow"], question=q["question"],
            besoins_attendus=tuple(sorted(q["besoins"])),
            besoins_obtenus=tuple(sorted(decision.besoins)),
            mode_attendu=q["mode"], mode_obtenu=decision.mode.value,
        ))
    return resultats


def metriques_routage(resultats: list[ResultatRoutage]) -> dict:
    def taux(liste):
        return round(sum(liste) / len(liste), 3) if liste else None

    react = [r for r in resultats if r.mode_attendu == "react"]
    direct = [r for r in resultats if r.mode_attendu == "direct"]
    par_langue = {
        langue: taux([r.mode_ok for r in resultats if r.langue == langue])
        for langue in sorted({r.langue for r in resultats})
    }
    return {
        "questions": len(resultats),
        "exactitude_mode": taux([r.mode_ok for r in resultats]),
        "exactitude_besoins": taux([r.besoins_ok for r in resultats]),
        "rappel_react": taux([r.mode_ok for r in react]),        # questions composées bien envoyées en ReAct
        "precision_direct": taux([r.mode_ok for r in direct]),   # questions simples restées en mode direct
        "par_langue": par_langue,
        "erreurs": [r.id for r in resultats if not (r.mode_ok and r.besoins_ok)],
    }


# ----------------------------------------------------------------------------- journal

EVENEMENTS_AGENT = ("react_boucle", "execution_outil", "rag_correctif", "verification_fraicheur",
                    "veille_divergence", "veille_alerte", "veille_passage")


def statistiques_journal(db: Session, depuis: datetime | None = None) -> dict:
    requete = select(JournalAction).where(JournalAction.evenement.in_(EVENEMENTS_AGENT))
    if depuis is not None:
        requete = requete.where(JournalAction.date_creation >= depuis)
    lignes = db.scalars(requete).all()

    boucles = [l for l in lignes if l.evenement == "react_boucle"]
    etapes = [len((l.details or {}).get("etapes", [])) for l in boucles]
    outils = [l for l in lignes if l.evenement == "execution_outil"]

    def repartition(evenement):
        return dict(Counter(l.statut for l in lignes if l.evenement == evenement))

    return {
        "boucles_react": len(boucles),
        "etapes_moyennes": round(sum(etapes) / len(etapes), 2) if etapes else None,
        "arrets_react": dict(Counter(l.statut for l in boucles)),
        "outils_executes": len(outils),
        "outils_par_statut": dict(Counter(l.statut for l in outils)),
        "outils_par_nom": dict(Counter(l.outil for l in outils)),
        "rag_correctif": repartition("rag_correctif"),
        "verifications_fraicheur": repartition("verification_fraicheur"),
        "veille_divergences": sum(1 for l in lignes if l.evenement == "veille_divergence"),
        "veille_alertes": sum(1 for l in lignes if l.evenement == "veille_alerte"),
        "veille_passages": sum(1 for l in lignes if l.evenement == "veille_passage"),
    }


# ----------------------------------------------------------------------------- rapport

def _pourcent(valeur: float | None) -> str:
    return "—" if valeur is None else f"{valeur * 100:.0f} %"


def rapport_routage(resultats: list[ResultatRoutage], metriques: dict) -> str:
    lignes = [
        "# Évaluation du router niveau 2 (mode direct ou ReAct)",
        "",
        f"- Questions : **{metriques['questions']}**",
        f"- Exactitude du mode : **{_pourcent(metriques['exactitude_mode'])}**",
        f"- Exactitude des besoins détectés : **{_pourcent(metriques['exactitude_besoins'])}**",
        f"- Questions composées envoyées en ReAct (rappel) : **{_pourcent(metriques['rappel_react'])}**",
        f"- Questions simples restées en mode direct : **{_pourcent(metriques['precision_direct'])}**",
        "",
        "| Langue | Exactitude du mode |",
        "|---|---|",
        *[f"| {langue} | {_pourcent(t)} |" for langue, t in metriques["par_langue"].items()],
        "",
        "| Id | Langue | Workflow | Mode attendu | Mode obtenu | Besoins obtenus | OK |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in resultats:
        ok = "✅" if r.mode_ok and r.besoins_ok else "❌"
        lignes.append(f"| {r.id} | {r.langue} | {r.workflow} | {r.mode_attendu} | {r.mode_obtenu} | "
                      f"{', '.join(r.besoins_obtenus) or '—'} | {ok} |")
    return "\n".join(lignes) + "\n"


def rapport_journal(stats: dict) -> str:
    def tableau(titre, repartition):
        if not repartition:
            return [f"**{titre}** : aucune donnée.", ""]
        return [f"**{titre}**", "", "| Valeur | Nombre |", "|---|---|",
                *[f"| {k} | {v} |" for k, v in sorted(repartition.items(), key=lambda kv: -kv[1])], ""]

    return "\n".join([
        "# Activité réelle de l'agent (journal_action)",
        "",
        f"- Boucles ReAct : **{stats['boucles_react']}** "
        f"(étapes moyennes : {stats['etapes_moyennes'] if stats['etapes_moyennes'] is not None else '—'})",
        f"- Outils exécutés : **{stats['outils_executes']}**",
        f"- Passages de veille : **{stats['veille_passages']}**, divergences signalées : "
        f"**{stats['veille_divergences']}**, alertes : **{stats['veille_alertes']}**",
        "",
        *tableau("Raisons d'arrêt des boucles ReAct", stats["arrets_react"]),
        *tableau("Outils par nom", stats["outils_par_nom"]),
        *tableau("Outils par statut", stats["outils_par_statut"]),
        *tableau("RAG correctif", stats["rag_correctif"]),
        *tableau("Vérifications de fraîcheur", stats["verifications_fraicheur"]),
    ])