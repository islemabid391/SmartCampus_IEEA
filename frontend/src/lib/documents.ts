import { authFetch } from "./auth";

export type TypeDocument = "brochure" | "faq" | "reglement" | "tarifs" | "autre";
export type StatutPublication = "brouillon" | "publie" | "archive";

export const TYPES_DOCUMENT: { value: TypeDocument; label: string }[] = [
  { value: "brochure", label: "Brochure" },
  { value: "faq", label: "FAQ" },
  { value: "reglement", label: "Règlement" },
  { value: "tarifs", label: "Tarifs" },
  { value: "autre", label: "Autre" },
];

export const STATUTS_PUBLICATION: { value: StatutPublication; label: string }[] = [
  { value: "brouillon", label: "Brouillon" },
  { value: "publie", label: "Publié" },
  { value: "archive", label: "Retiré" },
];

export function libelleType(value: string): string {
  return TYPES_DOCUMENT.find((t) => t.value === value)?.label ?? value;
}

export function libelleStatut(value: string): string {
  return STATUTS_PUBLICATION.find((s) => s.value === value)?.label ?? value;
}

export type DocumentItem = {
  id: number;
  etablissement_id: number;
  formation_id: number | null;
  titre: string;
  type_document: TypeDocument;
  langue: string | null;
  statut_publication: StatutPublication;
  date_creation: string;
  date_maj: string;
};

export type VersionItem = {
  id: number;
  numero_version: number;
  nom_fichier: string;
  format: string;
  taille_octets: number;
  est_courante: boolean;
  commentaire: string | null;
  date_import: string;
};

export type DocumentDetail = DocumentItem & { versions: VersionItem[] };

export type DocumentFiltres = {
  type_document?: TypeDocument | "";
  statut_publication?: StatutPublication | "";
};

export function listDocuments(filtres: DocumentFiltres = {}): Promise<DocumentItem[]> {
  const params = new URLSearchParams();
  if (filtres.type_document) params.set("type_document", filtres.type_document);
  if (filtres.statut_publication) params.set("statut_publication", filtres.statut_publication);
  params.set("limit", "100");
  return authFetch<DocumentItem[]>(`/documents?${params.toString()}`);
}

export function getDocument(id: number): Promise<DocumentDetail> {
  return authFetch<DocumentDetail>(`/documents/${id}`);
}

export type NouveauDocument = {
  fichier: File;
  titre: string;
  type_document: TypeDocument;
  langue?: string;
  commentaire?: string;
};

/** Importation : le document est créé en brouillon, version 1. */
export function importerDocument(data: NouveauDocument): Promise<DocumentDetail> {
  const form = new FormData();
  form.append("fichier", data.fichier);
  form.append("titre", data.titre);
  form.append("type_document", data.type_document);
  if (data.langue) form.append("langue", data.langue);
  if (data.commentaire) form.append("commentaire", data.commentaire);
  return authFetch<DocumentDetail>("/documents", { method: "POST", body: form });
}

export type ModificationDocument = {
  titre?: string;
  type_document?: TypeDocument;
  langue?: string;
};

export function modifierDocument(id: number, data: ModificationDocument): Promise<DocumentItem> {
  return authFetch<DocumentItem>(`/documents/${id}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/** Importation d'une nouvelle version du fichier. */
export function importerVersion(
  id: number,
  fichier: File,
  commentaire?: string
): Promise<VersionItem> {
  const form = new FormData();
  form.append("fichier", fichier);
  if (commentaire) form.append("commentaire", commentaire);
  return authFetch<VersionItem>(`/documents/${id}/versions`, { method: "POST", body: form });
}

export function publierDocument(id: number): Promise<DocumentItem> {
  return authFetch<DocumentItem>(`/documents/${id}/publier`, { method: "POST" });
}

export function retirerDocument(id: number): Promise<DocumentItem> {
  return authFetch<DocumentItem>(`/documents/${id}/retirer`, { method: "POST" });
}

export type HistoriqueItem = {
  id: number;
  document_id: number;
  version_id: number | null;
  objet: "document" | "version";
  type_operation: "ajout" | "modification" | "suppression";
  utilisateur_id: number | null;
  details: Record<string, unknown>;
  tache_id: number | null;
  date_changement: string;
};

/** Historique des mises à jour d'un document (du plus récent au plus ancien). */
export function getHistorique(id: number): Promise<HistoriqueItem[]> {
  return authFetch<HistoriqueItem[]>(`/documents/${id}/historique?limit=100`);
}
