import { apiFetch } from "./api";
import { getAccessToken } from "./auth";

function optionalAuthHeaders(): Record<string, string> {
  const jwt = getAccessToken();
  return jwt ? { Authorization: `Bearer ${jwt}` } : {};
}

export type Tarif = {
  id: number;
  etablissement?: string;
  filiere?: string;
  niveau?: string;
  montant_tnd?: number;
  montant_eur?: number | null;
  annee_universitaire?: string;
  est_officiel?: boolean;
  details?: string | null;
  [key: string]: unknown;
};

export type ConditionAdmission = {
  id: number;
  etablissement?: string;
  filiere?: string;
  niveau?: string;
  diplome_requis?: string;
  description?: string;
  est_officiel?: boolean;
  [key: string]: unknown;
};

// System / Health
export const getRoot = () => apiFetch<Record<string, unknown>>("/");
export const getHealth = () => apiFetch<{ status: string; [key: string]: unknown }>("/health");

// Tarifs
export const getTarifsOfficiels = () => apiFetch<Tarif[]>("/tarifs/officiels");
export const listTarifs = () => apiFetch<Tarif[]>("/tarifs", { headers: optionalAuthHeaders() });
export const getTarifById = (id: number) =>
  apiFetch<Tarif>(`/tarifs/${id}`, { headers: optionalAuthHeaders() });
export const createTarif = (payload: Record<string, unknown>) =>
  apiFetch<Tarif>("/tarifs", {
    method: "POST",
    headers: optionalAuthHeaders(),
    body: JSON.stringify(payload),
  });
export const updateTarif = (id: number, payload: Record<string, unknown>) =>
  apiFetch<Tarif>(`/tarifs/${id}`, {
    method: "PATCH",
    headers: optionalAuthHeaders(),
    body: JSON.stringify(payload),
  });
export const deleteTarif = (id: number) =>
  apiFetch<void>(`/tarifs/${id}`, {
    method: "DELETE",
    headers: optionalAuthHeaders(),
  });

// Conditions d'admission
export const getConditionsOfficielles = () =>
  apiFetch<ConditionAdmission[]>("/conditions-admission/officielles");
export const listConditions = () =>
  apiFetch<ConditionAdmission[]>("/conditions-admission", { headers: optionalAuthHeaders() });
export const getConditionById = (id: number) =>
  apiFetch<ConditionAdmission>(`/conditions-admission/${id}`, {
    headers: optionalAuthHeaders(),
  });
export const createCondition = (payload: Record<string, unknown>) =>
  apiFetch<ConditionAdmission>("/conditions-admission", {
    method: "POST",
    headers: optionalAuthHeaders(),
    body: JSON.stringify(payload),
  });
export const updateCondition = (id: number, payload: Record<string, unknown>) =>
  apiFetch<ConditionAdmission>(`/conditions-admission/${id}`, {
    method: "PATCH",
    headers: optionalAuthHeaders(),
    body: JSON.stringify(payload),
  });
export const deleteCondition = (id: number) =>
  apiFetch<void>(`/conditions-admission/${id}`, {
    method: "DELETE",
    headers: optionalAuthHeaders(),
  });