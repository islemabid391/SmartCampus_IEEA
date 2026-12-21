import { authFetch } from "./auth";

/** Rendez-vous du candidat (API SA-75, routes /me/rendez-vous). */

export type Creneau = {
  id: number;
  responsable_id: number;
  debut: string;
  fin: string;
  lieu_ou_lien: string | null;
  reserve: boolean;
};

export type RendezVous = {
  id: number;
  preinscription_id: number;
  creneau_id: number | null;
  responsable_id: number;
  responsable_nom: string | null;
  candidat_nom: string | null;
  formation_nom: string | null;
  date_heure: string;
  fin: string | null;
  statut: string;
  lieu_ou_lien: string | null;
};

export const listerCreneaux = (preinscriptionId: number) =>
  authFetch<Creneau[]>(`/me/rendez-vous/creneaux?preinscription_id=${preinscriptionId}`);

export const reserverCreneau = (preinscription_id: number, creneau_id: number) =>
  authFetch<RendezVous>("/me/rendez-vous", {
    method: "POST",
    body: JSON.stringify({ preinscription_id, creneau_id }),
  });

export const listerMesRendezVous = () => authFetch<RendezVous[]>("/me/rendez-vous");

export const STATUTS_RDV: Record<string, string> = {
  propose: "En attente de confirmation",
  confirme: "Confirmé",
  annule: "Annulé",
  realise: "Réalisé",
};

export const libelleStatutRdv = (statut: string) => STATUTS_RDV[statut] ?? statut;

/** Un seul rendez-vous actif par préinscription (règle du Backend). */
export const estActif = (r: RendezVous) => r.statut === "propose" || r.statut === "confirme";

const FUSEAU = "Africa/Tunis";

/** « mardi 5 janvier 2027 ». */
export function formaterJour(iso: string): string {
  return new Date(iso).toLocaleDateString("fr-FR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: FUSEAU,
  });
}

/** « 10:00 ». */
export function formaterHeure(iso: string): string {
  return new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: FUSEAU });
}

/** « 10:00 – 10:30 ». */
export function formaterPlage(debut: string, fin: string | null): string {
  return fin ? `${formaterHeure(debut)} – ${formaterHeure(fin)}` : formaterHeure(debut);
}

/** Regroupe les créneaux par jour, dans l'ordre chronologique. */
export function grouperParJour(creneaux: Creneau[]): { jour: string; creneaux: Creneau[] }[] {
  const tries = [...creneaux].sort((a, b) => Date.parse(a.debut) - Date.parse(b.debut));
  const groupes: { jour: string; creneaux: Creneau[] }[] = [];
  for (const c of tries) {
    const jour = formaterJour(c.debut);
    const dernier = groupes[groupes.length - 1];
    if (dernier?.jour === jour) dernier.creneaux.push(c);
    else groupes.push({ jour, creneaux: [c] });
  }
  return groupes;
}