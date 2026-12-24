// frontend/src/components/backoffice/TarifsManager.tsx
"use client";

import { useState, type FormEvent } from "react";
import {
  createTarif,
  deleteTarif,
  updateTarif,
  type FormationItem,
  type TarifItem,
} from "@/src/lib/backoffice";
import { messageErreur } from "@/src/lib/erreurs";

interface TarifsManagerProps {
  tarifs: TarifItem[];
  formations: FormationItem[];
  onSaved: (item: TarifItem, isEdit: boolean) => void;
  onDeleted: (id: number) => void;
}

export function TarifsManager({
  tarifs,
  formations,
  onSaved,
  onDeleted,
}: TarifsManagerProps) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formationId, setFormationId] = useState<number>(formations[0]?.id ?? 1);
  const [libelle, setLibelle] = useState("");
  const [montant, setMontant] = useState("");
  const [devise, setDevise] = useState("TND");
  const [periodicite, setPeriodicite] = useState("annuel");
  const [statut, setStatut] = useState("actif");
  const [dateDebut, setDateDebut] = useState("");
  const [dateFin, setDateFin] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function startEdit(t: TarifItem) {
    setEditingId(t.id);
    setFormationId(t.formation_id);
    setLibelle(t.libelle);
    setMontant(String(t.montant));
    setDevise(t.devise || "TND");
    setPeriodicite(t.periodicite || "annuel");
    setStatut(t.statut || "actif");
    setDateDebut(t.date_debut ? t.date_debut.slice(0, 10) : "");
    setDateFin(t.date_fin ? t.date_fin.slice(0, 10) : "");
    setError(null);
  }

  function resetForm() {
    setEditingId(null);
    setFormationId(formations[0]?.id ?? 1);
    setLibelle("");
    setMontant("");
    setDevise("TND");
    setPeriodicite("annuel");
    setStatut("actif");
    setDateDebut("");
    setDateFin("");
    setError(null);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const parsedMontant = Number(montant);
    if (!libelle.trim() || !montant.trim() || Number.isNaN(parsedMontant) || parsedMontant < 0) {
      setError("Veuillez renseigner un libellé et un montant positif.");
      return;
    }

    setSaving(true);
    try {
      const payload = {
        formation_id: Number(formationId),
        libelle: libelle.trim(),
        montant: parsedMontant,
        devise: devise.trim() || "TND",
        periodicite: periodicite || null,
        statut,
        date_debut: dateDebut || null,
        date_fin: dateFin || null,
      };
      const saved = editingId
        ? await updateTarif(editingId, payload)
        : await createTarif(payload);
      onSaved(saved, Boolean(editingId));
      resetForm();
    } catch (err) {
      setError(messageErreur(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: number) {
    setError(null);
    try {
      await deleteTarif(id);
      onDeleted(id);
      if (editingId === id) resetForm();
    } catch (err) {
      setError(messageErreur(err));
    }
  }

  return (
    <div className="bo-grid-2">
      <section className="bo-card">
        <div className="bo-card-head">
          <h2>Tarifs enregistrés ({tarifs.length})</h2>
        </div>

        {tarifs.length === 0 ? (
          <p className="bo-muted">Aucun tarif enregistré.</p>
        ) : (
          <div className="bo-table-wrap">
            <table className="bo-table">
              <thead>
                <tr>
                  <th>Libellé</th>
                  <th>Montant</th>
                  <th>Statut</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {tarifs.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <strong>{t.libelle}</strong>
                      <div className="bo-muted">
                        {formations.find((f) => f.id === t.formation_id)?.titre ?? `Formation #${t.formation_id}`}
                      </div>
                    </td>
                    <td>
                      {t.montant} {t.devise}
                    </td>
                    <td>{t.statut}</td>
                    <td className="bo-actions">
                      <button type="button" className="bo-btn-sm" onClick={() => startEdit(t)}>
                        Modifier
                      </button>
                      <button
                        type="button"
                        className="bo-btn-sm bo-btn-danger"
                        onClick={() => handleDelete(t.id)}
                      >
                        Supprimer
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="bo-card">
        <div className="bo-card-head">
          <h2>{editingId ? `Modifier le tarif #${editingId}` : "Nouveau tarif"}</h2>
        </div>

        <form onSubmit={handleSubmit} className="bo-form">
          <div className="bo-row-2">
            <div>
              <label htmlFor="tarif-formation">Formation</label>
              <select
                id="tarif-formation"
                value={formationId}
                onChange={(e) => setFormationId(Number(e.target.value))}
              >
                {formations.length === 0 ? (
                  <option value={1}>Formation #1</option>
                ) : (
                  formations.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.code} — {f.titre}
                    </option>
                  ))
                )}
              </select>
            </div>
            <div>
              <label htmlFor="tarif-statut">Statut</label>
              <select id="tarif-statut" value={statut} onChange={(e) => setStatut(e.target.value)}>
                <option value="actif">Actif</option>
                <option value="brouillon">Brouillon</option>
                <option value="archive">Archivé</option>
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="tarif-libelle">Libellé *</label>
            <input
              id="tarif-libelle"
              value={libelle}
              onChange={(e) => setLibelle(e.target.value)}
              placeholder="Frais de scolarité annuels"
              required
            />
          </div>

          <div className="bo-row-3">
            <div>
              <label htmlFor="tarif-montant">Montant *</label>
              <input
                id="tarif-montant"
                type="number"
                step="0.01"
                value={montant}
                onChange={(e) => setMontant(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="tarif-devise">Devise</label>
              <input id="tarif-devise" value={devise} onChange={(e) => setDevise(e.target.value)} />
            </div>
            <div>
              <label htmlFor="tarif-periodicite">Périodicité</label>
              <input
                id="tarif-periodicite"
                value={periodicite}
                onChange={(e) => setPeriodicite(e.target.value)}
              />
            </div>
          </div>

          <div className="bo-row-2">
            <div>
              <label htmlFor="tarif-debut">Début de validité</label>
              <input
                id="tarif-debut"
                type="date"
                value={dateDebut}
                onChange={(e) => setDateDebut(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="tarif-fin">Fin de validité</label>
              <input
                id="tarif-fin"
                type="date"
                value={dateFin}
                onChange={(e) => setDateFin(e.target.value)}
              />
            </div>
          </div>

          {error && (
            <p className="bo-error" role="alert">
              {error}
            </p>
          )}

          <div className="bo-actions">
            <button type="submit" className="bo-btn-primary" disabled={saving}>
              {saving ? "Enregistrement…" : editingId ? "Mettre à jour" : "Créer le tarif"}
            </button>
            {editingId && (
              <button type="button" className="bo-btn-secondary" onClick={resetForm}>
                Annuler
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
