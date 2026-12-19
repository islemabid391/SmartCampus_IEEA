import { ApiError } from "./api";
import { authFetch, getAccessToken } from "./auth";
import { clearToken, getStoredToken } from "./session";
import { STORAGE_KEYS, writeStorage } from "./storage";

export type RattachementApercu = {
  rattachable: boolean;
  nb_conversations: number;
  nb_messages: number;
};

function visitorHeaders(): Record<string, string> {
  const visitorToken = getStoredToken();
  return visitorToken ? { "x-session-token": visitorToken } : {};
}

/**
 * Aperçu de ce qui peut être associé au compte, ou null s'il n'y a rien à proposer
 * (pas de session visiteur, pas connecté, rien de rattachable).
 */
export async function getApercuRattachement(): Promise<RattachementApercu | null> {
  if (!getAccessToken() || !getStoredToken()) return null;
  try {
    const apercu = await authFetch<RattachementApercu>("/sessions/me/rattachement", {
      headers: visitorHeaders(),
    });
    return apercu.rattachable ? apercu : null;
  } catch (error) {
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) return null;
    throw error;
  }
}

/** À appeler UNIQUEMENT après l'accord explicite du candidat. Retourne le nombre de conversations associées. */
export async function accepterRattachement(): Promise<number> {
  if (!getAccessToken() || !getStoredToken()) {
    throw new ApiError(401, "Connexion ou session visiteur manquante.");
  }
  const result = await authFetch<{ conversations_rattachees: number }>(
    "/sessions/me/rattachement",
    {
      method: "POST",
      headers: visitorHeaders(),
      body: JSON.stringify({ consentement: true }),
    }
  );
  clearToken();
  writeStorage(STORAGE_KEYS.guestConversations, null);
  return result.conversations_rattachees;
}
