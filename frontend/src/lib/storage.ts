/** Accès protégé au localStorage (indisponible en navigation privée ou côté serveur). */
export const STORAGE_KEYS = {
  visitorToken: "smartcampus_visitor_token",
  accessToken: "smartcampus_access_token",
  role: "smartcampus_role",
  guestConversations: "smartcampus_guest_conversations",
  activeConversation: "smartcampus_active_conversation",
} as const;

export function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** Écrit la valeur, ou supprime la clé si la valeur est null. */
export function writeStorage(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* ignoré : la valeur ne survivra pas au rechargement */
  }
}
