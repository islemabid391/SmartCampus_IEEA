// frontend/src/components/backoffice/DocumentsRagManager.tsx
"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/src/lib/api";

interface DocumentRecord {
  id: number;
  titre: string;
  categorie?: string | null;
  statut?: string | null;
  version_courante?: number | null;
}

interface SyncState {
  en_attente?: number;
  en_cours?: number;
  termine?: number;
  echec?: number;
}

const ALLOWED_TYPES = ["reglement", "brochure", "faq", "tarifs", "autre"] as const;
type DocumentType = (typeof ALLOWED_TYPES)[number];

function normalizeDocType(value: string): DocumentType {
  const v = value.trim().toLowerCase();
  if ((ALLOWED_TYPES as readonly string[]).includes(v)) return v as DocumentType;
  if (v.includes("reglement")) return "reglement";
  if (v.includes("tarif")) return "tarifs";
  if (v.includes("faq")) return "faq";
  if (v.includes("brochure")) return "brochure";
  return "autre";
}

function extractList(raw: unknown): Record<string, unknown>[] {
  if (Array.isArray(raw)) return raw as Record<string, unknown>[];
  if (raw && typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    for (const k of ["items", "documents", "results", "data"]) {
      if (Array.isArray(obj[k])) return obj[k] as Record<string, unknown>[];
    }
  }
  return [];
}

function mapDocuments(raw: unknown): DocumentRecord[] {
  return extractList(raw).map((d, i) => ({
    id: Number(d.id ?? i + 1),
    titre: String(d.titre ?? d.nom ?? `Document #${i + 1}`),
    categorie: (d.categorie as string | null | undefined) ?? null,
    statut: (d.statut ?? d.statut_publication ?? null) as string | null,
    version_courante:
      typeof d.version_courante === "number" ? d.version_courante : null,
  }));
}

export function DocumentsRagManager() {
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [syncState, setSyncState] = useState<SyncState | null>(null);
  const [titre, setTitre] = useState("");
  const [categorie, setCategorie] = useState<DocumentType>("reglement");
  const [file, setFile] = useState<File | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [query, setQuery] = useState("");
  const [searchResult, setSearchResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [searching, setSearching] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    setError(null);
    const [docsRes, syncRes] = await Promise.allSettled([
      apiFetch<unknown>("/documents"),
      apiFetch<SyncState>("/synchronisation/etat"),
    ]);

    if (docsRes.status === "fulfilled") {
      setDocs(mapDocuments(docsRes.value));
    }

    if (syncRes.status === "fulfilled" && syncRes.value && typeof syncRes.value === "object") {
      setSyncState(syncRes.value);
    }
  }, []);

  useEffect(() => {
    let active = true;

    Promise.allSettled([
      apiFetch<unknown>("/documents"),
      apiFetch<SyncState>("/synchronisation/etat"),
    ]).then(([docsRes, syncRes]) => {
      if (!active) return;

      if (docsRes.status === "fulfilled") {
        setDocs(mapDocuments(docsRes.value));
      }

      if (syncRes.status === "fulfilled" && syncRes.value && typeof syncRes.value === "object") {
        setSyncState(syncRes.value);
      }
    });

    return () => {
      active = false;
    };
  }, []);

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    if (!file) {
      setError("Sélectionnez un fichier PDF ou DOCX.");
      return;
    }

    setBusy(true);
    try {
      const normalizedType = normalizeDocType(categorie);
      const formData = new FormData();
      formData.append("fichier", file);
      formData.append("titre", titre.trim() || file.name);
      formData.append("type_document", normalizedType);
      formData.append("categorie", normalizedType);

      await apiFetch("/documents", {
        method: "POST",
        body: formData,
      });
      setTitre("");
      setFile(null);
      setFileInputKey((k) => k + 1);
      setFeedback("Document ajouté en brouillon (v1).");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAction(id: number, action: "publier" | "retirer") {
    setError(null);
    setFeedback(null);
    try {
      await apiFetch(`/documents/${id}/${action}`, { method: "POST" });
      setFeedback(
        action === "publier"
          ? `Document #${id} publié.`
          : `Document #${id} retiré / archivé.`
      );
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action impossible.");
    }
  }

  async function handleIndexation() {
    setError(null);
    setFeedback(null);
    setBusy(true);
    try {
      await apiFetch("/documents/indexation", { method: "POST" });
      setFeedback("Indexation RAG lancée.");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indexation impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!query.trim() || searching) return;
    setError(null);
    setSearching(true);
    try {
      const res = await apiFetch<unknown>(
        `/recherche?q=${encodeURIComponent(query.trim())}`
      );
      setSearchResult(JSON.stringify(res, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Recherche impossible.");
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="bo-grid-2">
      <section className="bo-card">
        <div className="bo-card-head">
          <h2>Documents officiels ({docs.length})</h2>
          <div className="bo-actions">
            <button type="button" className="bo-btn-sm" onClick={() => refreshAll()}>
              Actualiser
            </button>
            <button
              type="button"
              className="bo-btn-primary"
              onClick={handleIndexation}
              disabled={busy}
            >
              Indexer RAG
            </button>
          </div>
        </div>

        {syncState && (
          <p className="bo-muted bo-mb">
            Sync : {syncState.termine ?? 0} terminés · {syncState.en_cours ?? 0} en cours ·{" "}
            {syncState.en_attente ?? 0} en attente · {syncState.echec ?? 0} échecs
          </p>
        )}

        {docs.length === 0 ? (
          <p className="bo-muted">Aucun document enregistré.</p>
        ) : (
          <div className="bo-table-wrap">
            <table className="bo-table">
              <thead>
                <tr>
                  <th>Titre</th>
                  <th>Statut</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <strong>{d.titre}</strong>
                      {d.version_courante ? (
                        <div className="bo-muted">v{d.version_courante}</div>
                      ) : null}
                    </td>
                    <td>{d.statut ?? "—"}</td>
                    <td className="bo-actions">
                      <button
                        type="button"
                        className="bo-btn-sm"
                        onClick={() => handleAction(d.id, "publier")}
                      >
                        Publier
                      </button>
                      <button
                        type="button"
                        className="bo-btn-sm bo-btn-danger"
                        onClick={() => handleAction(d.id, "retirer")}
                      >
                        Retirer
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
          <h2>Importer un document RAG</h2>
        </div>

        <form onSubmit={handleUpload} className="bo-form">
          <div>
            <label htmlFor="rag-titre">Titre</label>
            <input
              id="rag-titre"
              value={titre}
              onChange={(e) => setTitre(e.target.value)}
              placeholder="Règlement intérieur 2026/2027"
            />
          </div>

          <div>
            <label htmlFor="rag-cat">Catégorie</label>
            <select
              id="rag-cat"
              value={categorie}
              onChange={(e) => setCategorie(normalizeDocType(e.target.value))}
            >
              <option value="reglement">reglement</option>
              <option value="brochure">brochure</option>
              <option value="faq">faq</option>
              <option value="tarifs">tarifs</option>
              <option value="autre">autre</option>
            </select>
          </div>

          <div>
            <label htmlFor="rag-file">Fichier (PDF / DOCX) *</label>
            <input
              key={fileInputKey}
              id="rag-file"
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              required
            />
          </div>

          {error && (
            <p className="bo-error" role="alert">
              {error}
            </p>
          )}
          {feedback && <p className="bo-note">{feedback}</p>}

          <div className="bo-actions">
            <button type="submit" className="bo-btn-primary" disabled={busy}>
              {busy ? "Envoi…" : "Ajouter en brouillon"}
            </button>
          </div>
        </form>

        <hr style={{ margin: "18px 0", borderColor: "#e2e8f0" }} />

        <form onSubmit={handleSearch} className="bo-form">
          <label htmlFor="rag-search">Tester la recherche vectorielle</label>
          <div className="bo-actions" style={{ alignItems: "center", gap: 10 }}>
            <input
              id="rag-search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ex. DELF, absence examen…"
              disabled={searching}
            />
            <button type="submit" className="bo-btn-secondary" disabled={searching}>
              {searching ? "Recherche…" : "Rechercher"}
            </button>
            {searching && (
              <span
                className="bo-muted"
                role="status"
                aria-live="polite"
                style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    width: 14,
                    height: 14,
                    border: "2px solid currentColor",
                    borderRightColor: "transparent",
                    borderRadius: "50%",
                    display: "inline-block",
                    animation: "spin 0.8s linear infinite",
                  }}
                />
                Recherche en cours…
              </span>
            )}
          </div>
        </form>

        {searchResult && (
          <pre
            className="bo-note"
            style={{ maxHeight: 220, overflow: "auto", whiteSpace: "pre-wrap" }}
          >
            {searchResult}
          </pre>
        )}
      </section>
    </div>
  );
}
