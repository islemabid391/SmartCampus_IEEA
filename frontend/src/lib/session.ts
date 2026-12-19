import { ApiError, apiFetch, getVisitorToken, setVisitorToken } from "./api";

export type SessionCreated = {
  token: string;
  date_expiration: string;
  expire_dans_secondes: number;
};

export type SessionStatus = {
  statut: string;
  date_creation: string;
  date_expiration: string;
  expire_dans_secondes: number;
  messages_restants: number;
  conversations_restantes: number;
};

export const getStoredToken = getVisitorToken;

export function clearToken(): void {
  setVisitorToken(null);
}

const SESSION_INVALIDE = [401, 403, 404];

/** Crée une nouvelle session visiteur côté serveur et mémorise son jeton. */
export async function createSession(): Promise<string> {
  const created = await apiFetch<SessionCreated>("/sessions", {
    method: "POST",
    body: JSON.stringify({}),
  });
  setVisitorToken(created.token);
  return created.token;
}

export function getSessionStatus(): Promise<SessionStatus> {
  return apiFetch<SessionStatus>("/sessions/me");
}

/**
 * Retourne un jeton de session valide : réutilise celui du navigateur s'il est
 * encore accepté par le serveur, sinon en crée un nouveau.
 */
export async function ensureSession(): Promise<string> {
  const stored = getVisitorToken();
  if (stored) {
    try {
      await getSessionStatus();
      return stored;
    } catch (error) {
      if (!(error instanceof ApiError) || !SESSION_INVALIDE.includes(error.status)) {
        throw error;
      }
      clearToken(); // expirée ou inconnue : on en recrée une
    }
  }
  return createSession();
}

/** Termine volontairement la session visiteur. */
export async function endSession(): Promise<void> {
  if (!getVisitorToken()) return;
  try {
    await apiFetch<void>("/sessions/me", { method: "DELETE" });
  } catch (error) {
    if (!(error instanceof ApiError) || !SESSION_INVALIDE.includes(error.status)) {
      throw error;
    }
  }
  clearToken();
}
