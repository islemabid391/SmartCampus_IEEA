// frontend/src/components/backoffice/FormationsManager.tsx
"use client";

import { useMemo, useState } from "react";
import type { ConditionAdmissionItem, FormationItem } from "@/src/lib/backoffice";

interface FormationsManagerProps {
  formations: FormationItem[];
  conditions: ConditionAdmissionItem[];
}

export function FormationsManager({ formations, conditions }: FormationsManagerProps) {
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(formations[0]?.id ?? null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return formations;
    return formations.filter(
      (f) =>
        f.titre.toLowerCase().includes(q) ||
        f.code.toLowerCase().includes(q) ||
        (f.niveau ?? "").toLowerCase().includes(q) ||
        (f.etablissement_nom ?? "").toLowerCase().includes(q)
    );
  }, [formations, query]);

  const selected = filtered.find((f) => f.id === selectedId) ?? filtered[0] ?? null;
  const formationConditions = selected
    ? conditions.filter((c) => c.formation_id === selected.id)
    : [];

  return (
    <div className="bo-grid-2">
      <section className="bo-card">
        <div className="bo-card-head">
          <h2>Catalogue des formations ({filtered.length})</h2>
        </div>

        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Rechercher titre, code, niveau, école…"
          className="bo-mb"
        />

        {filtered.length === 0 ? (
          <p className="bo-muted">Aucune formation trouvée.</p>
        ) : (
          <ul className="bo-list">
            {filtered.map((f) => (
              <li key={f.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(f.id)}
                  className={`bo-list-item ${selected?.id === f.id ? "is-selected" : ""}`}
                >
                  <strong>{f.titre}</strong>
                  <span>
                    {f.code}
                    {f.niveau ? ` · ${f.niveau}` : ""}
                    {f.etablissement_nom ? ` · ${f.etablissement_nom}` : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="bo-card">
        <div className="bo-card-head">
          <h2>Détails &amp; conditions d&apos;admission</h2>
        </div>

        {!selected ? (
          <p className="bo-muted">Sélectionnez une formation pour consulter sa fiche.</p>
        ) : (
          <div className="bo-detail">
            <h3>{selected.titre}</h3>
            <p className="bo-muted">
              Code : <strong>{selected.code}</strong>
              {selected.duree_mois ? ` · Durée : ${selected.duree_mois} mois` : ""}
              {selected.statut_publication ? ` · Statut : ${selected.statut_publication}` : ""}
            </p>
            {selected.resume && <p>{selected.resume}</p>}

            <h4>Conditions d&apos;admission officielles</h4>
            {formationConditions.length > 0 ? (
              <ul className="bo-bullets">
                {formationConditions.map((c) => (
                  <li key={c.id}>
                    {c.libelle} — <em>{c.statut}</em>
                    {c.obligatoire ? " (obligatoire)" : ""}
                  </li>
                ))}
              </ul>
            ) : selected.conditions_admission && selected.conditions_admission.length > 0 ? (
              <ul className="bo-bullets">
                {selected.conditions_admission.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            ) : (
              <p className="bo-muted">Aucune condition enregistrée pour cette formation.</p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
