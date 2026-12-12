import { apiFetch, setVisitorToken } from "./api";
import { authFetch, getAccessToken } from "./auth";

export interface ConversationItem {
  id: number;
  titre?: string | null;
  langue_detectee?: string | null;
  date_creation?: string;
}

export interface ChatMessageItem {
  id?: number;
  role: "user" | "assistant" | string;
  contenu?: string;
  content?: string;
  date_creation?: string;
}

export interface ChatReplyPayload {
  reponse?: {
    id?: number;
    role?: string;
    contenu?: string;
    content?: string;
  };
  contenu?: string;
}

const GUEST_CONVS_KEY = "smartcampus_guest_conversations";

function getStoredGuestConversations(): ConversationItem[] {
  try {
    const raw = window.localStorage.getItem(GUEST_CONVS_KEY);
    return raw ? (JSON.parse(raw) as ConversationItem[]) : [];
  } catch {
    return [];
  }
}

function saveStoredGuestConversations(items: ConversationItem[]): void {
  try {
    window.localStorage.setItem(GUEST_CONVS_KEY, JSON.stringify(items));
  } catch {
    /* ignoré */
  }
}

export function clearStoredGuestConversations(): void {
  try {
    window.localStorage.removeItem(GUEST_CONVS_KEY);
  } catch {
    /* ignoré */
  }
}

export async function ensureVisitorSession(): Promise<void> {
  try {
    await apiFetch("/sessions/me");
  } catch {
    const created = await apiFetch<{ token?: string }>("/sessions", {
      method: "POST",
      body: JSON.stringify({}),
    }).catch(() => undefined);
    setVisitorToken(created?.token);
  }
}

export async function rattacherSessionAuCompte(): Promise<void> {
  const jwt = getAccessToken();
  if (!jwt) return;
  await authFetch("/sessions/me/rattachement", {
    method: "POST",
    body: JSON.stringify({}),
  }).catch(() => undefined);
}

export async function listConversations(): Promise<ConversationItem[]> {
  if (getAccessToken()) {
    return authFetch<ConversationItem[]>("/me/conversations").catch(() => []);
  }
  return getStoredGuestConversations();
}

export async function createConversation(
  langue?: string
): Promise<ConversationItem> {
  await ensureVisitorSession();
  const payload = langue ? { langue } : {};
  const created = getAccessToken()
    ? await authFetch<ConversationItem>("/conversations", {
        method: "POST",
        body: JSON.stringify(payload),
      })
    : await apiFetch<ConversationItem>("/conversations", {
        method: "POST",
        body: JSON.stringify(payload),
      });

  if (!getAccessToken() && created?.id) {
    const current = getStoredGuestConversations().filter(
      (c) => c.id !== created.id
    );
    saveStoredGuestConversations([created, ...current]);
  }
  return created;
}

export async function getConversationMessages(
  conversationId: number
): Promise<ChatMessageItem[]> {
  if (getAccessToken()) {
    return authFetch<ChatMessageItem[]>(
      `/me/conversations/${conversationId}/messages`
    ).catch(() =>
      apiFetch<ChatMessageItem[]>(
        `/conversations/${conversationId}/messages`
      ).catch(() => [])
    );
  }
  return apiFetch<ChatMessageItem[]>(
    `/conversations/${conversationId}/messages`
  ).catch(() => []);
}

export async function sendChatMessage(
  conversationId: number,
  question: string,
  langue?: string
): Promise<ChatReplyPayload> {
  const body = JSON.stringify({
    contenu: question,
    ...(langue ? { langue } : {}),
  });

  if (getAccessToken()) {
    return authFetch<ChatReplyPayload>(
      `/me/conversations/${conversationId}/chat`,
      { method: "POST", body }
    );
  }

  return apiFetch<ChatReplyPayload>(
    `/conversations/${conversationId}/chat`,
    { method: "POST", body }
  );
}

export async function resetConversationMemory(
  conversationId: number
): Promise<void> {
  const req = getAccessToken() ? authFetch : apiFetch;
  await req(`/conversations/${conversationId}/memoire`, {
    method: "DELETE",
  }).catch(() => undefined);
}