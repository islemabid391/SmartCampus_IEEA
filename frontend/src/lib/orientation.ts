import { apiFetch } from "./api";

export type ProfilOrientation = {
  niveau_scolaire?: string;
  section_bac?: string;
  centres_interet?: string[];
  objectif_professionnel?: string;
  moyenne?: number;
};

export type InformationManquante = { champ: string; libelle: string; question: string };

export type Recommandation = {
  formation_id: number;
  code: string;
  nom: string;
  cycle: string;
  duree_annees: number;
  etablissement: { code: string; nom: string };
  score: number;
  compatibilite: "forte" | "moyenne" | "faible";
  raisons: string[];
  prerequis: string[];
  a_verifier: string[];
};

export type FormationEcartee = { formation_id: number; nom: string; etablissement: string; raison: string };

export type ResultatOrientation = {
  complet: boolean;
  informations_manquantes: InformationManquante[];
  question: string | null;
  recommandations: Recommandation[];
  ecartees: FormationEcartee[];
  avertissement: string;
  regles: string;
};

// Les valeurs sont celles que le moteur d'orientation sait interpréter.
export const NIVEAUX = ["Terminale", "Bac obtenu", "Bac+2", "Bac+3 (licence)", "Mastère"];
export const SECTIONS = [
  "Mathématiques",
  "Sciences expérimentales",
  "Sciences techniques",
  "Informatique",
  "Économie et gestion",
  "Lettres",
  "Sport",
];
export const OBJECTIFS = ["Licence", "Cycle ingénieur", "Mastère"];

export const LIBELLE_COMPATIBILITE: Record<string, string> = {
  forte: "Compatibilité forte",
  moyenne: "Compatibilité moyenne",
  faible: "Compatibilité faible",
};

export const demanderOrientation = (profil: ProfilOrientation) =>
  apiFetch<ResultatOrientation>("/orientation", {
    method: "POST",
    body: JSON.stringify(profil),
    skipVisitorToken: true,
  });

/** « informatique, gestion » → ["informatique", "gestion"] (5 au maximum). */
export function listeInterets(texte: string): string[] {
  return texte
    .split(/[,;]/)
    .map((m) => m.trim())
    .filter(Boolean)
    .slice(0, 5);
}
