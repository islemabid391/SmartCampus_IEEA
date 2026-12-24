// frontend/src/components/backoffice/CandidatsTracker.tsx
"use client";

import { useMemo, useState } from "react";
import {
  annulerRendezVous,
  confirmerRendezVous,
  type CandidatSuiviItem,
} from "@/src/lib/backoffice";

interface CandidatsTrackerProps {
  candidats: CandidatSuiviItem[];
}

export function CandidatsTracker({ candidats }: CandidatsTrackerProps) {
  const [rows, setRows] = useState<CandidatSuiviItem[]>(candidats);
  const [filterSource, setFilterSource] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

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
      setFeedback(`Rendez-vous ${action === "confirmer" ? "confirmé" : "annulé"}.`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Action impossible.");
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

      {feedback && <p className="bo-note">{feedback}</p>}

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
