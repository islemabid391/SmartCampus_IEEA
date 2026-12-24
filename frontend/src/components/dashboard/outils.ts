import { messageErreur } from "@/src/lib/erreurs";

/** Message lisible pour le responsable, quelle que soit l'erreur renvoyée par l'API (voir lib/erreurs). */
export function messageApi(e: unknown): string {
  return messageErreur(e, "compte");
}

export function dateCourte(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
}

export function dateHeure(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
