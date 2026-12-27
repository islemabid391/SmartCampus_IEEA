import { ApiError, apiFetch, type ApiFetchOptions } from "./api";
import { readStorage, STORAGE_KEYS, writeStorage } from "./storage";

export type TokenResponse = {
  access_token: string;
  token_type: string;
  expires_in: number;
};

export type RegisterData = {
  email: string;
  mot_de_passe: string;
  nom: string;
  prenom: string;
  consentement_rgpd: boolean;
};

export type UtilisateurProfil = {
  id: number;
  email: string;
  nom: string;
  prenom: string;
  role?: string;
  date_creation?: string;
};

export function getAccessToken(): string | null {
  return readStorage(STORAGE_KEYS.accessToken);
}

export function isAuthenticated(): boolean {
  return getAccessToken() !== null;
}

export function logout(): void {
  writeStorage(STORAGE_KEYS.accessToken, null);
  writeStorage(STORAGE_KEYS.role, null);
  writeStorage(STORAGE_KEYS.activeConversation, null);
  writeStorage(STORAGE_KEYS.guestConversations, null);
}

export async function login(email: string, mot_de_passe: string): Promise<void> {
  const token = await apiFetch<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, mot_de_passe }),
    skipVisitorToken: true,
  });
  writeStorage(STORAGE_KEYS.accessToken, token.access_token);
  writeStorage(STORAGE_KEYS.activeConversation, null);
}

export async function register(data: RegisterData): Promise<void> {
  const token = await apiFetch<TokenResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify(data),
    skipVisitorToken: true,
  });
  writeStorage(STORAGE_KEYS.accessToken, token.access_token);
  writeStorage(STORAGE_KEYS.activeConversation, null);
}

/** Appel authentifié (Bearer) sans envoyer le jeton visiteur. */
export async function authFetch<T>(
  path: string,
  options?: ApiFetchOptions
): Promise<T> {
  const jwt = getAccessToken();
  if (!jwt) {
    throw new ApiError(401, "Connexion requise.");
  }
  const headers = new Headers(options?.headers);
  headers.set("Authorization", `Bearer ${jwt}`);

  try {
    return await apiFetch<T>(path, {
      ...options,
      skipVisitorToken: true,
      headers,
    });
  } catch (error) {
    // Jeton refusé (expiré ou révoqué) : on l'oublie et on prévient l'interface une seule fois.
    if (error instanceof ApiError && error.status === 401 && getAccessToken() === jwt) {
      logout();
      signalerSessionExpiree();
    }
    throw error;
  }
}

/** Événement émis quand l'API refuse le jeton : AuthProvider remet l'interface en mode visiteur. */
export const SESSION_EXPIREE = "smartcampus:session-expiree";

function signalerSessionExpiree(): void {
  try {
    window.dispatchEvent(new Event(SESSION_EXPIREE));
  } catch {
    /* hors navigateur */
  }
}

export async function getMe(): Promise<UtilisateurProfil> {
  const profil = await authFetch<UtilisateurProfil>("/auth/me");
  writeStorage(STORAGE_KEYS.role, profil.role ?? null); // le chat en a besoin pour choisir ses routes
  return profil;
}
