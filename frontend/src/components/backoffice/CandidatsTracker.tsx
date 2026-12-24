// frontend/src/components/backoffice/CandidatsTracker.tsx
"use client";

import { useMemo, useState } from "react";
import {
  annulerRendezVous,
  confirmerRendezVous,
  type CandidatSuiviItem,
  type FormationItem,
} from "@/src/lib/backoffice";
import { messageErreur } from "@/src/lib/erreurs";

interface CandidatsTrackerProps {
  candidats: CandidatSuiviItem[];
  /** Sert à afficher le nom de la formation quand l'API ne renvoie que son identifiant. */
  formations?: FormationItem[];
}

function nommerFormation(item: CandidatSuiviItem, formations: FormationItem[]): CandidatSuiviItem {
  const id = /^Formation #(\d+)$/.exec(item.formation)?.[1];
  const nom = id ? formations.find((f) => f.id === Number(id))?.titre : undefined;
  return nom ? { ...item, formation: nom } : item;
}

export function CandidatsTracker({ candidats, formations = [] }: CandidatsTrackerProps) {
  const [rows, setRows] = useState<CandidatSuiviItem[]>(() => candidats.map((c) => nommerFormation(c, formations)));
  const [filterSource, setFilterSource] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [feedback, setFeedback] = useState<{ type: "ok" | "erreur"; texte: string } | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((item) => {
      if (filterSource !== "all" && item.source !== filterSource) return false;
      if (!q) return true;
      return (
        item.candidat.toLowerCase().includes(q) ||
        item.formation.toLowerCase().includes(q) ||
        item.etat.toLowerCase().includes(q)
      );
    });
  }, [rows, filterSource, query]);

  async function handleRdvAction(item: CandidatSuiviItem, action: "confirmer" | "annuler") {
    const numericId = Number(item.id.replace("rdv-", ""));
    if (!numericId) return;
    setFeedback(null);
    try {
      if (action === "confirmer") {
        await confirmerRendezVous(numericId);
      } else {
        await annulerRendezVous(numericId);
      }
      setRows((prev) =>
        prev.map((r) =>
          r.id === item.id
            ? { ...r, etat: action === "confirmer" ? "confirme" : "annule" }
            : r
        )
      );
      setFeedback({ type: "ok", texte: `Rendez-vous ${action === "confirmer" ? "confirmé" : "annulé"}.` });
    } catch (err) {
      setFeedback({ type: "erreur", texte: messageErreur(err) });
    }
  }

  return (
    <section className="bo-card">
      <div className="bo-card-head">
        <h2>Suivi candidats &amp; dossiers ({filtered.length})</h2>
      </div>

      <div className="bo-filters">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filtrer par candidat, formation ou état…"
        />
        <select value={filterSource} onChange={(e) => setFilterSource(e.target.value)}>
          <option value="all">Tous les types</option>
          <option value="rendez-vous">Rendez-vous</option>
          <option value="equivalence">Équivalences</option>
          <option value="entretien">Entretiens</option>
        </select>
      </div>

      {feedback && (
        <p className={feedback.type === "ok" ? "bo-note" : "bo-error"} role={feedback.type === "ok" ? "status" : "alert"}>
          {feedback.texte}
        </p>
      )}

      {filtered.length === 0 ? (
        <p className="bo-muted">Aucun dossier à afficher pour le moment.</p>
      ) : (
        <div className="bo-table-wrap">
          <table className="bo-table">
            <thead>
              <tr>
                <th>Candidat</th>
                <th>Type</th>
                <th>Formation / Objet</th>
                <th>État</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((item) => (
                <tr key={item.id}>
                  <td>{item.candidat}</td>
                  <td>{item.source}</td>
                  <td>{item.formation}</td>
                  <td>{item.etat}</td>
                  <td className="bo-actions">
                    {item.source === "rendez-vous" && (
                      <>
                        <button
                          type="button"
                          className="bo-btn-sm"
                          onClick={() => handleRdvAction(item, "confirmer")}
                        >
                          Confirmer
                        </button>
                        <button
                          type="button"
                          className="bo-btn-sm bo-btn-danger"
                          onClick={() => handleRdvAction(item, "annuler")}
                        >
                          Annuler
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
