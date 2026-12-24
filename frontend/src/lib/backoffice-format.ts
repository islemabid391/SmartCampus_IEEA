// frontend/src/lib/backofficeFormat.ts

export type StatutPublication = "brouillon" | "publie" | "archive" | "actif";

export type EtatPreinscription =
  | "brouillon"
  | "soumise"
  | "en_etude"
  | "entretien_planifie"
  | "acceptee"
  | "refusee"
  | "liste_attente";

export type StatutRendezVous = "planifie" | "confirme" | "honore" | "annule";

export interface RendezVousItem {
  id: number;
  statut: StatutRendezVous;
}

export const PUBLICATION_LABELS: Record<StatutPublication, string> = {
  brouillon: "Brouillon",
  publie: "Publié",
  archive: "Archivé",
  actif: "Actif",
};

export const PREINSCRIPTION_LABELS: Record<EtatPreinscription, string> = {
  brouillon: "Brouillon",
  soumise: "Soumise",
  en_etude: "En étude",
  entretien_planifie: "Entretien planifié",
  acceptee: "Acceptée",
  refusee: "Refusée",
  liste_attente: "Liste d'attente",
};

export const RDV_LABELS: Record<StatutRendezVous, string> = {
  planifie: "Planifié",
  confirme: "Confirmé",
  honore: "Honoré",
  annule: "Annulé",
};

export function toDateInputValue(iso?: string | null): string {
  if (!iso) return "";
  return iso.slice(0, 10);
}

function parseDateSafe(value: string): Date {
  // Évite le décalage UTC sur les dates YYYY-MM-DD
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split("-").map(Number);
    return new Date(y, m - 1, d);
  }
  return new Date(value);
}

export function formatDateFr(iso?: string | null): string {
  if (!iso) return "—";
  const d = parseDateSafe(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTimeFr(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("fr-FR", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatMontant(montant: number, devise: string): string {
  const code = (devise || "TND").trim().toUpperCase();
  try {
    return new Intl.NumberFormat("fr-FR", {
      style: "currency",
      currency: code,
      maximumFractionDigits: 0,
    }).format(montant);
  } catch {
    return `${montant} ${code}`;
  }
}

export function isValiditeActive(
  debut?: string | null,
  fin?: string | null,
  now = new Date()
): boolean {
  const start = debut ? parseDateSafe(debut) : null;
  const end = fin ? parseDateSafe(fin) : null;

  if (start && !Number.isNaN(start.getTime()) && start > now) {
    return false;
  }
  if (end && !Number.isNaN(end.getTime())) {
    const endOfDay = new Date(end);
    if (/^\d{4}-\d{2}-\d{2}$/.test(fin ?? "")) {
      endOfDay.setHours(23, 59, 59, 999);
    }
    if (endOfDay < now) {
      return false;
    }
  }
  return true;
}
