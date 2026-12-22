"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Chargement, Erreur } from "@/src/components/catalogue/Etats";
import {
  getHistorique,
  libelleType,
  listDocuments,
  type DocumentItem,
  type HistoriqueItem,
} from "@/src/lib/documents";
import {
  getEtatSynchronisation,
  libelleOperation,
  libelleStatutTache,
  listTaches,
  relancerEchecs,
  relancerTache,
  STATUTS_TACHE,
  type EtatSynchronisation,
  type StatutTache,
  type TacheSynchronisation,
} from "@/src/lib/synchronisation";
import { Badge, type Ton } from "./Badge";
import { DashboardDialog } from "./DashboardDialog";
import { dateHeure, messageApi } from "./outils";

type Donnees = { etat: EtatSynchronisation; taches: TacheSynchronisation[]; documents: DocumentItem[] };
type Etat =
  | { statut: "chargement" }
  | { statut: "erreur"; message: string }
  | { statut: "pret"; donnees: Donnees };
type Message = { type: "ok" | "erreur"; texte: string };

const TON_TACHE: Record<StatutTache, Ton> = {
  en_attente: "attente",
  en_cours: "cours",
  termine: "ok",
  echec: "erreur",
};

const INTERVALLE_MS = 8000;

function formaterValeur(v: unknown): string {
  if (v === null || v === undefined || v === "") return "vide";
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

/** Résumé lisible d'une ligne d'historique (le champ `details` est un JSON libre côté base). */
function resumerDetails(item: HistoriqueItem): string {
  const d = item.details ?? {};
  const champs = d.champs as Record<string, { avant?: unknown; apres?: unknown }> | undefined;
  if (champs && typeof champs === "object" && Object.keys(champs).length > 0) {
    return Object.entries(champs)
      .map(([nom, c]) => `${nom} : ${formaterValeur(c?.avant)} → ${formaterValeur(c?.apres)}`)
      .join(" · ");
  }
  if (item.objet === "version") {
    const parts = [
      d.numero_version !== undefined ? `version ${formaterValeur(d.numero_version)}` : "",
      d.nom_fichier ? String(d.nom_fichier) : "",
      d.commentaire ? `« ${String(d.commentaire)} »` : "",
    ].filter(Boolean);
    if (parts.length) return parts.join(" · ");
  }
  if (d.titre) return String(d.titre);
  return Object.keys(d).length ? JSON.stringify(d) : "—";
}

export function SuiviTraitement() {
  const [etat, setEtat] = useState<Etat>({ statut: "chargement" });
  const [rechargement, setRechargement] = useState(0);
  const [message, setMessage] = useState<Message | null>(null);
  const [filtre, setFiltre] = useState<StatutTache | "">("");
  const [actionEnCours, setActionEnCours] = useState<number | "tous" | null>(null);

  const [docHistorique, setDocHistorique] = useState<DocumentItem | null>(null);
  const [historique, setHistorique] = useState<HistoriqueItem[]>([]);
  const [histEtat, setHistEtat] = useState<"chargement" | "erreur" | "pret">("chargement");
  const [histMessage, setHistMessage] = useState<string | null>(null);

  const recuperer = useCallback(async (): Promise<Donnees> => {
    const [etatSync, taches, documents] = await Promise.all([
      getEtatSynchronisation(),
      listTaches(200),
      listDocuments(),
    ]);
    return { etat: etatSync, taches, documents };
  }, []);

  useEffect(() => {
    let actif = true;
    recuperer()
      .then((donnees) => {
        if (actif) setEtat({ statut: "pret", donnees });
      })
      .catch((e) => {
        if (actif) setEtat({ statut: "erreur", message: messageApi(e) });
      });
    return () => {
      actif = false;
    };
  }, [recuperer, rechargement]);

  const actualiser = () => setRechargement((n) => n + 1);
  const reessayer = () => {
    setEtat({ statut: "chargement" });
    actualiser();
  };

  // Rafraîchissement automatique tant qu'un traitement est en attente ou en cours.
  const enTraitement =
    etat.statut === "pret" && etat.donnees.etat.en_attente + etat.donnees.etat.en_cours > 0;
  useEffect(() => {
    if (!enTraitement) return;
    const minuteur = setInterval(() => setRechargement((n) => n + 1), INTERVALLE_MS);
    return () => clearInterval(minuteur);
  }, [enTraitement]);

  // Dernière tâche de chaque document (l'API renvoie les tâches de la plus récente à la plus ancienne).
  const lignes = useMemo(() => {
    if (etat.statut !== "pret") return [];
    const { taches, documents } = etat.donnees;
    const derniere = new Map<number, TacheSynchronisation>();
    for (const t of taches) if (!derniere.has(t.document_id)) derniere.set(t.document_id, t);
    const docs = new Map(documents.map((d) => [d.id, d]));
    return [...new Set<number>([...docs.keys(), ...derniere.keys()])]
      .map((id) => ({ id, document: docs.get(id) ?? null, tache: derniere.get(id) ?? null }))
      .filter((l) => (filtre ? l.tache?.statut === filtre : true))
      .sort((a, b) => (b.tache?.id ?? 0) - (a.tache?.id ?? 0) || b.id - a.id);
  }, [etat, filtre]);

  async function relancer(tache: TacheSynchronisation) {
    setActionEnCours(tache.id);
    setMessage(null);
    try {
      await relancerTache(tache.id);
      setMessage({ type: "ok", texte: "Traitement relancé : il repasse en attente." });
      actualiser();
    } catch (e) {
      setMessage({ type: "erreur", texte: messageApi(e) });
    } finally {
      setActionEnCours(null);
    }
  }

  async function toutRelancer() {
    setActionEnCours("tous");
    setMessage(null);
    try {
      const relancees = await relancerEchecs();
      setMessage({
        type: "ok",
        texte: relancees.length
          ? `${relancees.length} traitement${relancees.length > 1 ? "s" : ""} relancé${relancees.length > 1 ? "s" : ""}.`
          : "Aucun traitement à relancer.",
      });
      actualiser();
    } catch (e) {
      setMessage({ type: "erreur", texte: messageApi(e) });
    } finally {
      setActionEnCours(null);
    }
  }

  async function ouvrirHistorique(doc: DocumentItem) {
    setDocHistorique(doc);
    setHistorique([]);
    setHistMessage(null);
    setHistEtat("chargement");
    try {
      setHistorique(await getHistorique(doc.id));
      setHistEtat("pret");
    } catch (e) {
      setHistMessage(messageApi(e));
      setHistEtat("erreur");
    }
  }

  const donnees = etat.statut === "pret" ? etat.donnees : null;

  return (
    <>
      {etat.statut === "chargement" && <Chargement texte="Chargement du suivi…" />}
      {etat.statut === "erreur" && <Erreur message={etat.message} onRetry={reessayer} />}

      {donnees && (
        <>
          <div className="sc-dash-stats" role="group" aria-label="Répartition des traitements">
            {STATUTS_TACHE.map((s) => (
              <div key={s.value} className="sc-dash-stat" data-ton={TON_TACHE[s.value]}>
                <strong>{donnees.etat[s.value]}</strong>
                <span>{s.label}</span>
              </div>
            ))}
          </div>

          <p className="sc-dash-worker" role="status">
            <span className="sc-dot" data-online={donnees.etat.worker_actif} aria-hidden="true" />
            {donnees.etat.worker_actif ? "Traitement automatique actif" : "Traitement automatique à l'arrêt"}
          </p>

          <div className="sc-cat-filters">
            <label className="sc-field">
              <span>Statut du traitement</span>
              <select value={filtre} onChange={(e) => setFiltre(e.target.value as StatutTache | "")}>
                <option value="">Tous</option>
                {STATUTS_TACHE.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="sc-actions sc-dash-bar">
            <button
              type="button"
              className="sc-btn sc-btn-primary"
              onClick={toutRelancer}
              disabled={donnees.etat.echec === 0 || actionEnCours === "tous"}
            >
              Relancer tous les échecs
            </button>
            <button type="button" className="sc-btn sc-btn-line" onClick={actualiser}>
              Actualiser
            </button>
          </div>

          {message && (
            <div
              className={`sc-banner ${message.type === "ok" ? "sc-banner-ok" : "sc-banner-error"}`}
              role={message.type === "ok" ? "status" : "alert"}
            >
              <p>{message.texte}</p>
              <button type="button" className="sc-btn sc-btn-quiet sc-btn-sm" onClick={() => setMessage(null)}>
                Fermer
              </button>
            </div>
          )}

          {lignes.length === 0 ? (
            <p className="sc-cat-state">
              {filtre
                ? "Aucun document ne correspond à ce statut."
                : "Aucun traitement pour le moment. Un traitement démarre quand un document est publié."}
            </p>
          ) : (
            <div className="sc-cat-tablewrap">
              <table className="sc-cat-table">
                <caption className="sc-sr-only">Statut de traitement de chaque document</caption>
                <thead>
                  <tr>
                    <th scope="col">Document</th>
                    <th scope="col">Traitement</th>
                    <th scope="col">Détail</th>
                    <th scope="col">Dernière activité</th>
                    <th scope="col">Erreur</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {lignes.map(({ id, document, tache }) => (
                    <tr key={id}>
                      <th scope="row">
                        {document?.titre ?? `Document #${id}`}
                        <span className="sc-dash-sub">
                          #{id}
                          {document ? ` · ${libelleType(document.type_document)}` : ""}
                        </span>
                      </th>
                      <td>
                        {tache ? (
                          <Badge ton={TON_TACHE[tache.statut]}>{libelleStatutTache(tache.statut)}</Badge>
                        ) : (
                          <Badge ton="neutre">Non traité</Badge>
                        )}
                      </td>
                      <td>
                        {tache ? (
                          <>
                            {libelleOperation(tache.type_operation)}
                            <span className="sc-dash-sub">
                              {tache.nb_chunks} passage{tache.nb_chunks > 1 ? "s" : ""} · {tache.nb_tentatives} essai
                              {tache.nb_tentatives > 1 ? "s" : ""}
                            </span>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>{tache ? dateHeure(tache.date_fin ?? tache.date_debut) : "—"}</td>
                      <td>
                        {tache?.message_erreur ? (
                          <details className="sc-dash-erreur">
                            <summary>Voir l&apos;erreur</summary>
                            <p>{tache.message_erreur}</p>
                          </details>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>
                        <div className="sc-dash-row-actions">
                          {document && (
                            <button
                              type="button"
                              className="sc-btn sc-btn-line sc-btn-sm"
                              onClick={() => ouvrirHistorique(document)}
                              aria-label={`Historique de ${document.titre}`}
                            >
                              Historique
                            </button>
                          )}
                          {tache?.statut === "echec" && (
                            <button
                              type="button"
                              className="sc-btn sc-btn-primary sc-btn-sm"
                              onClick={() => relancer(tache)}
                              disabled={actionEnCours === tache.id}
                              aria-label={`Relancer le traitement de ${document?.titre ?? `document ${id}`}`}
                            >
                              Relancer
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      <DashboardDialog
        open={docHistorique !== null}
        titre={docHistorique ? `Historique · ${docHistorique.titre}` : "Historique"}
        onClose={() => setDocHistorique(null)}
        large
      >
        {histEtat === "chargement" && <Chargement texte="Chargement de l'historique…" />}
        {histEtat === "erreur" && (
          <p className="sc-form-error" role="alert">
            {histMessage}
          </p>
        )}
        {histEtat === "pret" && historique.length === 0 && (
          <p className="sc-cat-state">Aucune modification enregistrée pour ce document.</p>
        )}
        {histEtat === "pret" && historique.length > 0 && (
          <ul className="sc-dash-history">
            {historique.map((h) => (
              <li key={h.id}>
                <p className="sc-dash-history-head">
                  <strong>
                    {libelleOperation(h.type_operation)} {h.objet === "version" ? "d'une version" : "du document"}
                  </strong>
                  <span>{dateHeure(h.date_changement)}</span>
                </p>
                <p className="sc-cat-muted">{resumerDetails(h)}</p>
                {h.tache_id && <p className="sc-dash-sub">Traitement #{h.tache_id}</p>}
              </li>
            ))}
          </ul>
        )}
      </DashboardDialog>
    </>
  );
}
