"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  createCreneauResponsable,
  deleteCreneauResponsable,
  listCreneauxResponsable,
  type CreneauItem,
} from "@/src/lib/backoffice";

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso || "—";
  return d.toLocaleString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDuree(debutIso: string, finIso: string): string {
  const start = new Date(debutIso).getTime();
  const end = new Date(finIso).getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return "—";
  const mins = Math.round((end - start) / 60000);
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  const r = mins % 60;
  return r === 0 ? `${h} h` : `${h} h ${r} min`;
}

function isSafeHttpUrl(value: string): boolean {
  try {
    const u = new URL(value);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch {
    return false;
  }
}

export function CreneauxManager() {
  const [items, setItems] = useState<CreneauItem[]>([]);
  const [aVenir, setAVenir] = useState(true);
  const [statutFilter, setStatutFilter] = useState<"all" | "libre" | "reserve">("all");
  const [refreshKey, setRefreshKey] = useState(0);

  const [debut, setDebut] = useState("");
  const [fin, setFin] = useState("");
  const [lieuOuLien, setLieuOuLien] = useState("");

  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<{
    type: "ok" | "err";
    text: string;
  } | null>(null);

  const requestKey = `${aVenir}-${refreshKey}`;
  const loading = loadedKey !== requestKey;

  useEffect(() => {
    let cancelled = false;
    listCreneauxResponsable(aVenir)
      .then((data) => {
        if (!cancelled) {
          setItems(data);
          setLoadedKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setFeedback({
            type: "err",
            text: err instanceof Error ? err.message : "Chargement impossible.",
          });
          setLoadedKey(requestKey);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [aVenir, refreshKey, requestKey]);

  const stats = useMemo(() => {
    const total = items.length;
    const reserves = items.filter((c) => c.reserve).length;
    return { total, libres: total - reserves, reserves };
  }, [items]);

  const visibleItems = useMemo(() => {
    if (statutFilter === "libre") return items.filter((c) => !c.reserve);
    if (statutFilter === "reserve") return items.filter((c) => c.reserve);
    return items;
  }, [items, statutFilter]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setFeedback(null);

    const startDate = new Date(debut);
    const endDate = new Date(fin);
    if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) {
      setFeedback({
        type: "err",
        text: "Veuillez saisir une date de début et de fin valides.",
      });
      return;
    }
    if (endDate <= startDate) {
      setFeedback({
        type: "err",
        text: "L'heure de fin doit être postérieure à l'heure de début.",
      });
      return;
    }

    setSubmitting(true);
    try {
      await createCreneauResponsable({
        debut: startDate.toISOString(),
        fin: endDate.toISOString(),
        lieu_ou_lien: lieuOuLien.trim() || null,
      });
      setDebut("");
      setFin("");
      setLieuOuLien("");
      setFeedback({ type: "ok", text: "Créneau publié avec succès." });
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Création impossible.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: number) {
    setFeedback(null);
    setDeletingId(id);
    try {
      await deleteCreneauResponsable(id);
      setItems((prev) => prev.filter((c) => c.id !== id));
      setConfirmId(null);
      setFeedback({ type: "ok", text: "Créneau supprimé." });
    } catch (err) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Suppression impossible.",
      });
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <section className="bo-card bo-creneaux">
      <div className="bo-creneaux-head">
        <div>
          <h2>Créneaux de rendez-vous ({stats.total})</h2>
          <p className="bo-subtitle-sm">
            Publiez des créneaux disponibles pour les candidats de votre établissement.
          </p>
        </div>

        <div className="bo-creneaux-toolbar">
          <label className="bo-check">
            <input
              type="checkbox"
              checked={aVenir}
              onChange={(e) => {
                setFeedback(null);
                setConfirmId(null);
                setAVenir(e.target.checked);
              }}
            />
            <span>À venir uniquement</span>
          </label>
          <button
            type="button"
            className="bo-btn-secondary"
            onClick={() => {
              setConfirmId(null);
              setRefreshKey((k) => k + 1);
            }}
            disabled={loading}
          >
            Actualiser
          </button>
        </div>
      </div>

      <form className="bo-creneaux-form" onSubmit={handleCreate}>
        <div className="bo-field">
          <label htmlFor="creneau-debut">Début</label>
          <input
            id="creneau-debut"
            type="datetime-local"
            value={debut}
            onChange={(e) => setDebut(e.target.value)}
            required
          />
        </div>

        <div className="bo-field">
          <label htmlFor="creneau-fin">Fin</label>
          <input
            id="creneau-fin"
            type="datetime-local"
            value={fin}
            onChange={(e) => setFin(e.target.value)}
            required
          />
        </div>

        <div className="bo-field">
          <label htmlFor="creneau-lieu">Lieu ou lien visio (optionnel)</label>
          <input
            id="creneau-lieu"
            type="text"
            value={lieuOuLien}
            onChange={(e) => setLieuOuLien(e.target.value)}
            placeholder="Ex. Bureau B12 ou https://meet..."
          />
        </div>

        <button type="submit" className="bo-btn-primary" disabled={submitting}>
          {submitting ? "Publication…" : "Publier le créneau"}
        </button>
      </form>

      {feedback && (
        <p
          className={`bo-alert ${feedback.type === "ok" ? "is-ok" : "is-err"}`}
          role="status"
        >
          {feedback.text}
        </p>
      )}

      <div className="bo-creneaux-summary">
        <div className="bo-pills" role="group" aria-label="Filtrer par état">
          <button
            type="button"
            className={`bo-pill ${statutFilter === "all" ? "is-active" : ""}`}
            onClick={() => setStatutFilter("all")}
          >
            Tous ({stats.total})
          </button>
          <button
            type="button"
            className={`bo-pill ${statutFilter === "libre" ? "is-active" : ""}`}
            onClick={() => setStatutFilter("libre")}
          >
            Libres ({stats.libres})
          </button>
          <button
            type="button"
            className={`bo-pill ${statutFilter === "reserve" ? "is-active" : ""}`}
            onClick={() => setStatutFilter("reserve")}
          >
            Réservés ({stats.reserves})
          </button>
        </div>
      </div>

      {loading ? (
        <div className="bo-empty-box">Chargement des créneaux…</div>
      ) : visibleItems.length === 0 ? (
        <div className="bo-empty-box">
          Aucun créneau à afficher pour ce filtre.
        </div>
      ) : (
        <div className="bo-table-wrap">
          <table className="bo-table bo-creneaux-table">
            <thead>
              <tr>
                <th>Début</th>
                <th>Fin</th>
                <th>Durée</th>
                <th>Lieu / Lien visio</th>
                <th>État</th>
                <th className="bo-col-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {visibleItems.map((c) => {
                const lieu = c.lieu_ou_lien?.trim() || "";
                const isUrl = lieu ? isSafeHttpUrl(lieu) : false;
                const isConfirming = confirmId === c.id;
                return (
                  <tr key={c.id}>
                    <td className="bo-nowrap">{formatDateTime(c.debut)}</td>
                    <td className="bo-nowrap">{formatDateTime(c.fin)}</td>
                    <td className="bo-nowrap bo-muted-cell">
                      {formatDuree(c.debut, c.fin)}
                    </td>
                    <td className="bo-lieu-cell">
                      {!lieu ? (
                        <span className="bo-muted-cell">—</span>
                      ) : isUrl ? (
                        <a
                          href={lieu}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="bo-link"
                        >
                          {lieu}
                        </a>
                      ) : (
                        lieu
                      )}
                    </td>
                    <td>
                      <span
                        className={`bo-badge ${c.reserve ? "is-reserved" : "is-free"}`}
                      >
                        {c.reserve ? "Réservé" : "Libre"}
                      </span>
                    </td>
                    <td className="bo-col-right bo-nowrap">
                      {c.reserve ? (
                        <span className="bo-muted-cell">Verrouillé</span>
                      ) : isConfirming ? (
                        <span className="bo-confirm-group">
                          <button
                            type="button"
                            className="bo-btn-sm bo-btn-danger"
                            disabled={deletingId === c.id}
                            onClick={() => handleDelete(c.id)}
                          >
                            {deletingId === c.id ? "Suppression…" : "Confirmer"}
                          </button>
                          <button
                            type="button"
                            className="bo-btn-sm bo-btn-ghost"
                            disabled={deletingId === c.id}
                            onClick={() => setConfirmId(null)}
                          >
                            Annuler
                          </button>
                        </span>
                      ) : (
                        <button
                          type="button"
                          className="bo-btn-sm bo-btn-danger"
                          onClick={() => setConfirmId(c.id)}
                        >
                          Supprimer
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
