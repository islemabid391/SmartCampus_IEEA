"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Chargement, Erreur } from "@/src/components/catalogue/Etats";
import {
  getDocument,
  importerDocument,
  importerVersion,
  libelleStatut,
  libelleType,
  listDocuments,
  modifierDocument,
  publierDocument,
  retirerDocument,
  STATUTS_PUBLICATION,
  TYPES_DOCUMENT,
  type DocumentItem,
  type ModificationDocument,
  type StatutPublication,
  type TypeDocument,
} from "@/src/lib/documents";
import { Badge, type Ton } from "./Badge";
import { DashboardDialog } from "./DashboardDialog";
import { dateCourte, messageApi } from "./outils";

type Ligne = DocumentItem & { version: number | null };
type Etat =
  | { statut: "chargement" }
  | { statut: "erreur"; message: string }
  | { statut: "pret"; lignes: Ligne[] };
type Message = { type: "ok" | "erreur"; texte: string };

type Formulaire = {
  mode: "importer" | "modifier";
  document?: Ligne;
  titre: string;
  type_document: TypeDocument;
  langue: string;
  commentaire: string;
  fichier: File | null;
};

const TON_STATUT: Record<StatutPublication, Ton> = {
  brouillon: "attente",
  publie: "ok",
  archive: "neutre",
};

function normaliser(texte: string): string {
  return texte.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

export function DocumentsManager() {
  const [etat, setEtat] = useState<Etat>({ statut: "chargement" });
  const [rechargement, setRechargement] = useState(0);
  const [message, setMessage] = useState<Message | null>(null);

  const [recherche, setRecherche] = useState("");
  const [filtreType, setFiltreType] = useState<TypeDocument | "">("");
  const [filtreStatut, setFiltreStatut] = useState<StatutPublication | "">("");

  const [formulaire, setFormulaire] = useState<Formulaire | null>(null);
  const [erreurForm, setErreurForm] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const [aRetirer, setARetirer] = useState<Ligne | null>(null);
  const [actionEnCours, setActionEnCours] = useState<number | null>(null);

  // Liste + numéro de la version courante de chaque document (la liste de l'API ne le donne pas).
  const recuperer = useCallback(async (): Promise<Ligne[]> => {
    const docs = await listDocuments({ type_document: filtreType, statut_publication: filtreStatut });
    return Promise.all(
      docs.map(async (d): Promise<Ligne> => {
        try {
          const detail = await getDocument(d.id);
          const courante = detail.versions.find((v) => v.est_courante) ?? detail.versions[0];
          return { ...d, version: courante?.numero_version ?? null };
        } catch {
          return { ...d, version: null };
        }
      })
    );
  }, [filtreType, filtreStatut]);

  useEffect(() => {
    let actif = true;
    recuperer()
      .then((lignes) => {
        if (actif) setEtat({ statut: "pret", lignes });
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

  const lignesAffichees = useMemo(() => {
    if (etat.statut !== "pret") return [];
    const q = normaliser(recherche.trim());
    return q ? etat.lignes.filter((l) => normaliser(l.titre).includes(q)) : etat.lignes;
  }, [etat, recherche]);

  // ---------- Importer / modifier ----------
  function ouvrirImport() {
    setErreurForm(null);
    setFormulaire({
      mode: "importer",
      titre: "",
      type_document: "brochure",
      langue: "fr",
      commentaire: "",
      fichier: null,
    });
  }

  function ouvrirModification(l: Ligne) {
    setErreurForm(null);
    setFormulaire({
      mode: "modifier",
      document: l,
      titre: l.titre,
      type_document: l.type_document,
      langue: l.langue ?? "",
      commentaire: "",
      fichier: null,
    });
  }

  async function soumettre(e: FormEvent) {
    e.preventDefault();
    if (!formulaire) return;
    setEnvoi(true);
    setErreurForm(null);
    try {
      if (formulaire.mode === "importer") {
        if (!formulaire.fichier) throw new Error("Choisissez un fichier (PDF, DOCX ou TXT).");
        await importerDocument({
          fichier: formulaire.fichier,
          titre: formulaire.titre.trim(),
          type_document: formulaire.type_document,
          langue: formulaire.langue.trim() || undefined,
          commentaire: formulaire.commentaire.trim() || undefined,
        });
        setMessage({ type: "ok", texte: "Document importé en brouillon (version 1). Publiez-le pour que l'assistant l'utilise." });
      } else if (formulaire.document) {
        const doc = formulaire.document;
        const modif: ModificationDocument = {};
        if (formulaire.titre.trim() !== doc.titre) modif.titre = formulaire.titre.trim();
        if (formulaire.type_document !== doc.type_document) modif.type_document = formulaire.type_document;
        if (formulaire.langue.trim() !== (doc.langue ?? "")) modif.langue = formulaire.langue.trim();
        if (Object.keys(modif).length > 0) await modifierDocument(doc.id, modif);
        if (formulaire.fichier) {
          await importerVersion(doc.id, formulaire.fichier, formulaire.commentaire.trim() || undefined);
        }
        setMessage({ type: "ok", texte: "Document mis à jour." });
      }
      setFormulaire(null);
      actualiser();
    } catch (err) {
      setErreurForm(messageApi(err));
    } finally {
      setEnvoi(false);
    }
  }

  // ---------- Publier / retirer ----------
  async function publier(l: Ligne) {
    setActionEnCours(l.id);
    setMessage(null);
    try {
      await publierDocument(l.id);
      setMessage({ type: "ok", texte: `« ${l.titre} » est publié. Son traitement démarre automatiquement.` });
      actualiser();
    } catch (err) {
      setMessage({ type: "erreur", texte: messageApi(err) });
    } finally {
      setActionEnCours(null);
    }
  }

  async function confirmerRetrait() {
    if (!aRetirer) return;
    const l = aRetirer;
    setActionEnCours(l.id);
    setMessage(null);
    try {
      await retirerDocument(l.id);
      setMessage({ type: "ok", texte: `« ${l.titre} » est retiré.` });
      actualiser();
    } catch (err) {
      setMessage({ type: "erreur", texte: messageApi(err) });
    } finally {
      setARetirer(null);
      setActionEnCours(null);
    }
  }

  const modifier = formulaire?.mode === "modifier";

  return (
    <>
      <div className="sc-cat-filters">
        <label className="sc-field">
          <span>Rechercher</span>
          <input
            type="search"
            value={recherche}
            onChange={(e) => setRecherche(e.target.value)}
            placeholder="Titre du document"
          />
        </label>
        <label className="sc-field">
          <span>Catégorie</span>
          <select value={filtreType} onChange={(e) => setFiltreType(e.target.value as TypeDocument | "")}>
            <option value="">Toutes</option>
            {TYPES_DOCUMENT.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <label className="sc-field">
          <span>Statut</span>
          <select
            value={filtreStatut}
            onChange={(e) => setFiltreStatut(e.target.value as StatutPublication | "")}
          >
            <option value="">Tous</option>
            {STATUTS_PUBLICATION.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="sc-actions sc-dash-bar">
        <button type="button" className="sc-btn sc-btn-primary" onClick={ouvrirImport}>
          Importer un document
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

      {etat.statut === "chargement" && <Chargement texte="Chargement des documents…" />}
      {etat.statut === "erreur" && <Erreur message={etat.message} onRetry={reessayer} />}
      {etat.statut === "pret" && lignesAffichees.length === 0 && (
        <p className="sc-cat-state">
          {etat.lignes.length === 0
            ? "Aucun document pour le moment. Importez le premier avec « Importer un document »."
            : "Aucun document ne correspond à votre recherche."}
        </p>
      )}
      {etat.statut === "pret" && lignesAffichees.length > 0 && (
        <>
          <p className="sc-cat-count" role="status">
            {lignesAffichees.length} document{lignesAffichees.length > 1 ? "s" : ""}
          </p>
          <div className="sc-cat-tablewrap">
            <table className="sc-cat-table">
              <caption className="sc-sr-only">Documents officiels</caption>
              <thead>
                <tr>
                  <th scope="col">Titre</th>
                  <th scope="col">Catégorie</th>
                  <th scope="col">Version</th>
                  <th scope="col">Statut</th>
                  <th scope="col">Mis à jour</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {lignesAffichees.map((l) => (
                  <tr key={l.id}>
                    <th scope="row">
                      {l.titre}
                      <span className="sc-dash-sub">
                        #{l.id}
                        {l.langue ? ` · ${l.langue}` : ""}
                      </span>
                    </th>
                    <td>
                      <span className="sc-cat-badge">{libelleType(l.type_document)}</span>
                    </td>
                    <td>{l.version ? `v${l.version}` : "—"}</td>
                    <td>
                      <Badge ton={TON_STATUT[l.statut_publication]}>{libelleStatut(l.statut_publication)}</Badge>
                    </td>
                    <td>{dateCourte(l.date_maj)}</td>
                    <td>
                      <div className="sc-dash-row-actions">
                        <button
                          type="button"
                          className="sc-btn sc-btn-line sc-btn-sm"
                          onClick={() => ouvrirModification(l)}
                          aria-label={`Modifier ${l.titre}`}
                        >
                          Modifier
                        </button>
                        <button
                          type="button"
                          className="sc-btn sc-btn-line sc-btn-sm"
                          onClick={() => publier(l)}
                          disabled={l.statut_publication === "publie" || actionEnCours === l.id}
                          aria-label={`Publier ${l.titre}`}
                        >
                          Publier
                        </button>
                        <button
                          type="button"
                          className="sc-btn sc-btn-line sc-btn-sm sc-btn-danger-line"
                          onClick={() => setARetirer(l)}
                          disabled={l.statut_publication === "archive" || actionEnCours === l.id}
                          aria-label={`Retirer ${l.titre}`}
                        >
                          Retirer
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <DashboardDialog
        open={formulaire !== null}
        titre={modifier ? "Modifier le document" : "Importer un document"}
        onClose={() => !envoi && setFormulaire(null)}
      >
        {formulaire && (
          <form className="sc-cat-form sc-dash-form" onSubmit={soumettre}>
            <label className="sc-field sc-field-wide">
              <span>Titre</span>
              <input
                required
                maxLength={255}
                value={formulaire.titre}
                onChange={(e) => setFormulaire({ ...formulaire, titre: e.target.value })}
              />
            </label>
            <label className="sc-field">
              <span>Catégorie</span>
              <select
                value={formulaire.type_document}
                onChange={(e) => setFormulaire({ ...formulaire, type_document: e.target.value as TypeDocument })}
              >
                {TYPES_DOCUMENT.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="sc-field">
              <span>Langue</span>
              <input
                maxLength={20}
                placeholder="fr"
                value={formulaire.langue}
                onChange={(e) => setFormulaire({ ...formulaire, langue: e.target.value })}
              />
            </label>
            <label className="sc-field sc-field-wide">
              <span>{modifier ? "Nouvelle version du fichier (facultatif)" : "Fichier"}</span>
              <input
                type="file"
                accept=".pdf,.docx,.txt"
                aria-required={!modifier}
                onChange={(e) => setFormulaire({ ...formulaire, fichier: e.target.files?.[0] ?? null })}
              />
              <small>Formats acceptés : PDF, DOCX, TXT.</small>
            </label>
            {(!modifier || formulaire.fichier) && (
              <label className="sc-field sc-field-wide">
                <span>Commentaire (facultatif)</span>
                <textarea
                  value={formulaire.commentaire}
                  onChange={(e) => setFormulaire({ ...formulaire, commentaire: e.target.value })}
                />
              </label>
            )}
            {erreurForm && (
              <p className="sc-form-error sc-field-wide" role="alert">
                {erreurForm}
              </p>
            )}
            <div className="sc-actions">
              <button type="submit" className="sc-btn sc-btn-primary" disabled={envoi}>
                {envoi ? "Envoi en cours…" : modifier ? "Enregistrer" : "Importer"}
              </button>
              <button type="button" className="sc-btn sc-btn-line" onClick={() => setFormulaire(null)} disabled={envoi}>
                Annuler
              </button>
            </div>
          </form>
        )}
      </DashboardDialog>

      <DashboardDialog open={aRetirer !== null} titre="Retirer ce document ?" onClose={() => setARetirer(null)}>
        {aRetirer && (
          <>
            <p className="sc-auth-lead">
              <strong>{aRetirer.titre}</strong> sera archivé : l&apos;assistant ne s&apos;appuiera plus sur ce document pour
              répondre aux candidats.
            </p>
            <div className="sc-actions">
              <button
                type="button"
                className="sc-btn sc-btn-danger"
                onClick={confirmerRetrait}
                disabled={actionEnCours === aRetirer.id}
              >
                Retirer le document
              </button>
              <button type="button" className="sc-btn sc-btn-line" onClick={() => setARetirer(null)}>
                Annuler
              </button>
            </div>
          </>
        )}
      </DashboardDialog>
    </>
  );
}
