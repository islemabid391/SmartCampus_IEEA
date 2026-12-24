import { readStorage, STORAGE_KEYS, writeStorage } from "./storage";

const RAW_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export const API_V1_BASE = RAW_BASE.endsWith("/api/v1")
  ? RAW_BASE
  : `${RAW_BASE}/api/v1`;

export type ApiFetchOptions = RequestInit & {
  /** Exclut x-session-token (utile pour les routes /auth/* et /me/*). */
  skipVisitorToken?: boolean;
  /** Exclut Authorization: Bearer (utile pour login/register si nécessaire). */
  skipAuth?: boolean;
};

/** Erreur renvoyée par l'API. status = 0 quand le serveur est injoignable. */
export class ApiError extends Error {
  readonly status: number;
  /** Requête à l'origine de l'erreur, ex. « POST /conversations/7/chat » (aide au diagnostic). */
  readonly requete?: string;

  constructor(status: number, message: string, requete?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requete = requete;
  }
}

/** Jeton de la session visiteur (un seul emplacement pour toute l'application). */
export function getVisitorToken(): string | null {
  return readStorage(STORAGE_KEYS.visitorToken);
}

export function setVisitorToken(token: string | null | undefined): void {
  writeStorage(STORAGE_KEYS.visitorToken, token || null);
}

function getAccessTokenFromStorage(): string | null {
  const keys = STORAGE_KEYS as Record<string, string | undefined>;
  const candidate =
    keys.accessToken ?? keys.authToken ?? keys.token ?? "smartcampus_access_token";
  return readStorage(candidate);
}

function messageFromBody(data: unknown, fallback: string): string {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  // Détail structuré, ex. { message, champs_manquants } renvoyé par la préinscription.
  const message = (detail as { message?: unknown } | null)?.message;
  if (typeof message === "string") return message;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: unknown } | undefined;
    if (typeof first?.msg === "string") return first.msg;
  }
  return fallback;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { skipVisitorToken = false, skipAuth = false, ...fetchOptions } = options;
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const headers = new Headers(fetchOptions.headers);

  if (!headers.has("Content-Type") && typeof fetchOptions.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  if (!skipAuth && !headers.has("Authorization")) {
    const accessToken = getAccessTokenFromStorage();
    if (accessToken) {
      headers.set("Authorization", `Bearer ${accessToken}`);
    }
  }

  if (!skipVisitorToken) {
    const visitorToken = getVisitorToken();
    if (visitorToken && !headers.has("x-session-token")) {
      headers.set("x-session-token", visitorToken);
    }
  }

  const requete = `${(fetchOptions.method ?? "GET").toUpperCase()} ${cleanPath}`;
  let response: Response;
  try {
    response = await fetch(`${API_V1_BASE}${cleanPath}`, {
      ...fetchOptions,
      credentials: "include",
      headers,
    });
  } catch {
    throw new ApiError(0, "Le serveur ne répond pas.", requete);
  }

  if (!response.ok) {
    let message = `Erreur HTTP ${response.status}`;
    try {
      message = messageFromBody(await response.json(), message);
    } catch {
      /* réponse non JSON */
    }
    throw new ApiError(response.status, message, requete);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

export function checkBackendHealth(): Promise<{ status?: string }> {
  return apiFetch<{ status?: string }>("/health");
}
