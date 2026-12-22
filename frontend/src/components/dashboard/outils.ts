import { ApiError } from "@/src/lib/api";
import { messageErreur } from "@/src/lib/catalogue";

/** Message lisible pour le responsable, quelle que soit l'erreur renvoyée par l'API. */
export function messageApi(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 0) return "Le serveur ne répond pas. Vérifiez votre connexion, puis réessayez.";
    if (e.status === 401) return "Votre session a expiré. Reconnectez-vous pour continuer.";
    if (e.status === 403) return "Cette action est réservée aux responsables.";
  }
  return messageErreur(e);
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
