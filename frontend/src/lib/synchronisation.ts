import { authFetch } from "./auth";

export type StatutTache = "en_attente" | "en_cours" | "termine" | "echec";

export const STATUTS_TACHE: { value: StatutTache; label: string }[] = [
  { value: "en_attente", label: "En attente" },
  { value: "en_cours", label: "En cours" },
  { value: "termine", label: "Terminé" },
  { value: "echec", label: "Échec" },
];

export function libelleStatutTache(value: string): string {
  return STATUTS_TACHE.find((s) => s.value === value)?.label ?? value;
}

export function libelleOperation(value: string): string {
  const map: Record<string, string> = {
    ajout: "Ajout",
    modification: "Modification",
    suppression: "Suppression",
  };
  return map[value] ?? value;
}

export type EtatSynchronisation = {
  worker_actif: boolean;
  en_attente: number;
  en_cours: number;
  termine: number;
  echec: number;
};

export type TacheSynchronisation = {
  id: number;
  document_id: number;
  version_id: number | null;
  type_operation: string;
  statut: StatutTache;
  nb_chunks: number;
  nb_tentatives: number;
  message_erreur: string | null;
  date_debut: string | null;
  date_fin: string | null;
};

export function getEtatSynchronisation(): Promise<EtatSynchronisation> {
  return authFetch<EtatSynchronisation>("/synchronisation/etat");
}

export function listTaches(limite = 200): Promise<TacheSynchronisation[]> {
  return authFetch<TacheSynchronisation[]>(`/synchronisation/taches?limite=${limite}`);
}

/** Relance une tâche en échec : elle repasse « en attente » (réservé au responsable). */
export function relancerTache(id: number): Promise<TacheSynchronisation> {
  return authFetch<TacheSynchronisation>(`/synchronisation/taches/${id}/relancer`, {
    method: "POST",
  });
}

export function relancerEchecs(): Promise<TacheSynchronisation[]> {
  return authFetch<TacheSynchronisation[]>("/synchronisation/relancer-echecs", {
    method: "POST",
  });
}
