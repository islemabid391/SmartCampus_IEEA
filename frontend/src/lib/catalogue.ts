import { apiFetch } from "./api";
import { messageErreur as traduireErreur } from "./erreurs";

export type Etablissement = { id: number; code: string; nom: string };

export type TarifPublic = {
  frais_scolarite: string | number;
  devise: string;
  modalites_paiement: string | null;
  valide_du: string | null;
  valide_au: string | null;
};

export type ConditionPublique = {
  type: string;
  description: string | null;
  valeur_min: string | number | null;
  niveau_requis: string | null;
};

export type Specialite = { nom: string; description: string | null };
export type Passerelle = { formation_cible: string; conditions: string | null };

export type FormationResume = {
  id: number;
  code: string;
  nom: string;
  cycle: string;
  duree_annees: number;
  modalites: string | null;
  langue: string | null;
  description: string | null;
  etablissement: Etablissement;
  specialites: string[];
  tarif: TarifPublic | null;
};

export type FormationDetail = FormationResume & {
  debouches: string | null;
  source_url: string | null;
  programme: Specialite[];
  prerequis: ConditionPublique[];
  tarifs: TarifPublic[];
  passerelles: Passerelle[];
};

// Routes publiques : aucun jeton visiteur n'est nécessaire.
export const listerFormations = () =>
  apiFetch<FormationResume[]>("/formations", { skipVisitorToken: true });

export const lireFormation = (id: number | string) =>
  apiFetch<FormationDetail>(`/formations/${id}`, { skipVisitorToken: true });

export const CYCLES: Record<string, string> = {
  licence: "Licence",
  prepa: "Cycle préparatoire",
  ingenieur: "Cycle ingénieur",
  autre: "Autre",
};

export const TYPES_CONDITION: Record<string, string> = {
  diplome: "Diplôme requis",
  moyenne: "Moyenne minimale",
  concours: "Concours",
  dossier: "Étude de dossier",
};

export function libelleCycle(cycle: string): string {
  return CYCLES[cycle] ?? cycle;
}

export function libelleDuree(annees: number): string {
  return `${annees} an${annees > 1 ? "s" : ""}`;
}

/** « 3500.00 » + « TND » → « 3 500 TND ». */
export function formaterMontant(montant: string | number, devise: string): string {
  const n = Number(montant);
  if (!Number.isFinite(n)) return `${montant} ${devise}`;
  const texte = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 })
    .format(n)
    .replace(/[\u202f\u00a0]/g, " ");
  return `${texte} ${devise}`;
}

export function libelleCondition(c: ConditionPublique): string {
  const base = c.description?.trim();
  const extra: string[] = [];
  if (c.niveau_requis) extra.push(`niveau ${c.niveau_requis}`);
  if (c.valeur_min !== null && c.valeur_min !== undefined && c.valeur_min !== "") {
    extra.push(`minimum ${Number(c.valeur_min)}`);
  }
  return [base, extra.join(", ")].filter(Boolean).join(" : ") || "Voir l'établissement";
}

export function formaterDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? null
    : d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
}

/** Message d'erreur lisible : même traduction que le reste de l'application (voir lib/erreurs). */
export function messageErreur(e: unknown): string {
  return traduireErreur(e, "public");
}
