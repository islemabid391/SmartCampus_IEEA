import { authFetch } from "./auth";

/** Préinscription du candidat (API SA-74, routes /me/preinscriptions). */

export type NiveauEtudes = "bac" | "bac+1" | "bac+2" | "licence" | "master" | "autre";

export type InformationsCandidat = {
  telephone?: string | null;
  date_naissance?: string | null;
  nationalite?: string | null;
  ville?: string | null;
  niveau_etudes?: NiveauEtudes | null;
  diplome_obtenu?: string | null;
  etablissement_origine?: string | null;
  annee_obtention?: number | null;
  moyenne?: number | null;
  motivation?: string | null;
};

export type Preinscription = {
  id: number;
  formation_id: number;
  formation_nom: string | null;
  statut: string;
  consentement: boolean;
  telephone: string | null;
  date_naissance: string | null;
  nationalite: string | null;
  ville: string | null;
  niveau_etudes: string | null;
  diplome_obtenu: string | null;
  etablissement_origine: string | null;
  annee_obtention: number | null;
  /** Décimal renvoyé sous forme de texte (« 14.50 »). */
  moyenne: string | number | null;
  motivation: string | null;
  champs_manquants: string[];
  date_creation: string;
  date_modification: string | null;
  date_soumission: string | null;
};

export const listerPreinscriptions = () => authFetch<Preinscription[]>("/me/preinscriptions");

export const creerPreinscription = (formation_id: number, infos: InformationsCandidat) =>
  authFetch<Preinscription>("/me/preinscriptions", {
    method: "POST",
    body: JSON.stringify({ formation_id, ...infos }),
  });

export const modifierPreinscription = (id: number, infos: InformationsCandidat) =>
  authFetch<Preinscription>(`/me/preinscriptions/${id}`, { method: "PUT", body: JSON.stringify(infos) });

export const soumettrePreinscription = (id: number) =>
  authFetch<Preinscription>(`/me/preinscriptions/${id}/soumettre`, {
    method: "POST",
    body: JSON.stringify({ consentement: true }),
  });

// ------------------------------------------------------------------ libellés

export const NIVEAUX_ETUDES: { valeur: NiveauEtudes; libelle: string }[] = [
  { valeur: "bac", libelle: "Baccalauréat" },
  { valeur: "bac+1", libelle: "Bac + 1" },
  { valeur: "bac+2", libelle: "Bac + 2" },
  { valeur: "licence", libelle: "Licence" },
  { valeur: "master", libelle: "Master ou mastère" },
  { valeur: "autre", libelle: "Autre" },
];

export function libelleNiveau(valeur: string | null | undefined): string {
  return NIVEAUX_ETUDES.find((n) => n.valeur === valeur)?.libelle ?? valeur ?? "";
}

/** Champs exigés par le Backend avant la soumission (CHAMPS_OBLIGATOIRES). */
export const CHAMPS_OBLIGATOIRES = [
  "telephone",
  "date_naissance",
  "nationalite",
  "niveau_etudes",
  "diplome_obtenu",
  "etablissement_origine",
  "annee_obtention",
  "moyenne",
] as const;

export type Champ = (typeof CHAMPS_OBLIGATOIRES)[number] | "ville" | "motivation";

export const LIBELLES: Record<Champ, string> = {
  telephone: "Téléphone",
  date_naissance: "Date de naissance",
  nationalite: "Nationalité",
  ville: "Ville (facultatif)",
  niveau_etudes: "Niveau d'études",
  diplome_obtenu: "Dernier diplôme obtenu",
  etablissement_origine: "Établissement d'origine",
  annee_obtention: "Année d'obtention",
  moyenne: "Moyenne obtenue (sur 20)",
  motivation: "Motivation (facultatif)",
};

export const STATUTS: Record<string, string> = {
  brouillon: "Brouillon",
  soumise: "Soumise",
  en_cours: "En cours d'étude",
  acceptee: "Acceptée",
  refusee: "Refusée",
};

export const libelleStatut = (statut: string) => STATUTS[statut] ?? statut;

/** Une préinscription soumise ou en cours d'étude ouvre la prise de rendez-vous (règle SA-75). */
export const peutPrendreRendezVous = (p: Preinscription) => p.statut === "soumise" || p.statut === "en_cours";

// ------------------------------------------------------------------ saisie et contrôles

export type Saisie = Record<Champ, string>;

export const SAISIE_VIDE: Saisie = {
  telephone: "",
  date_naissance: "",
  nationalite: "",
  ville: "",
  niveau_etudes: "",
  diplome_obtenu: "",
  etablissement_origine: "",
  annee_obtention: "",
  moyenne: "",
  motivation: "",
};

export const MOTIVATION_MAX = 2000;
export const ANNEE_MIN = 1980;

/** Reprend un brouillon enregistré dans le formulaire. */
export function saisieDepuis(p: Preinscription): Saisie {
  const texte = (v: string | number | null) => (v === null || v === undefined ? "" : String(v));
  return {
    telephone: texte(p.telephone),
    date_naissance: texte(p.date_naissance),
    nationalite: texte(p.nationalite),
    ville: texte(p.ville),
    niveau_etudes: texte(p.niveau_etudes),
    diplome_obtenu: texte(p.diplome_obtenu),
    etablissement_origine: texte(p.etablissement_origine),
    annee_obtention: texte(p.annee_obtention),
    moyenne: p.moyenne === null ? "" : String(Number(p.moyenne)).replace(".", ","),
    motivation: texte(p.motivation),
  };
}

const nombre = (v: string) => Number(v.trim().replace(",", "."));

function ageAu(naissance: Date, aujourdhui: Date): number {
  return (aujourdhui.getTime() - naissance.getTime()) / (365.25 * 24 * 3600 * 1000);
}

/** Mêmes contrôles que le Backend : renvoie un message par champ invalide. */
export function verifierSaisie(s: Saisie, aujourdhui = new Date()): Partial<Record<Champ, string>> {
  const erreurs: Partial<Record<Champ, string>> = {};
  for (const champ of CHAMPS_OBLIGATOIRES) {
    if (!s[champ].trim()) erreurs[champ] = "À renseigner";
  }

  const tel = s.telephone.trim();
  if (tel) {
    const chiffres = tel.replace(/\D/g, "").length;
    if (!/^[\d+ .\-()]+$/.test(tel) || chiffres < 7 || chiffres > 15) {
      erreurs.telephone = "Numéro invalide (7 à 15 chiffres).";
    }
  }

  if (s.date_naissance) {
    const d = new Date(`${s.date_naissance}T00:00:00`);
    const age = ageAu(d, aujourdhui);
    if (Number.isNaN(d.getTime()) || age < 14 || age > 80) {
      erreurs.date_naissance = "L'âge doit être compris entre 14 et 80 ans.";
    }
  }

  const anneeMax = aujourdhui.getFullYear() + 1;
  if (s.annee_obtention.trim()) {
    const a = Number(s.annee_obtention.trim());
    if (!Number.isInteger(a) || a < ANNEE_MIN || a > anneeMax) {
      erreurs.annee_obtention = `Année entre ${ANNEE_MIN} et ${anneeMax}.`;
    }
  }

  if (s.moyenne.trim()) {
    const m = nombre(s.moyenne);
    if (!/^\d{1,2}([.,]\d{1,2})?$/.test(s.moyenne.trim()) || !(m >= 0 && m <= 20)) {
      erreurs.moyenne = "Moyenne entre 0 et 20 (deux décimales au plus).";
    }
  }

  if (s.motivation.length > MOTIVATION_MAX) {
    erreurs.motivation = `${MOTIVATION_MAX} caractères au plus.`;
  }
  return erreurs;
}

/** Corps envoyé à l'API : champs nettoyés, nombres convertis, champs vides à null. */
export function versInformations(s: Saisie): InformationsCandidat {
  const t = (v: string) => v.trim().replace(/\s+/g, " ") || null;
  return {
    telephone: t(s.telephone),
    date_naissance: s.date_naissance || null,
    nationalite: t(s.nationalite),
    ville: t(s.ville),
    niveau_etudes: (s.niveau_etudes || null) as NiveauEtudes | null,
    diplome_obtenu: t(s.diplome_obtenu),
    etablissement_origine: t(s.etablissement_origine),
    annee_obtention: s.annee_obtention.trim() ? Number(s.annee_obtention.trim()) : null,
    moyenne: s.moyenne.trim() ? nombre(s.moyenne) : null,
    motivation: s.motivation.trim() || null,
  };
}

export function formaterDateCourte(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
}