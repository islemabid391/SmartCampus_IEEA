import { ApiError, apiFetch } from "./api";
import { authFetch, getAccessToken } from "./auth";
import { ensureSession } from "./session";
import { readStorage, STORAGE_KEYS, writeStorage } from "./storage";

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

/** Source officielle citée par l'agent (schéma SourceReponse du Backend, SA-55). */
export interface SourceItem {
  document_id?: number;
  titre_document?: string | null;
  type_document?: string | null;
  version_id?: number | null;
  numero_version?: number | null;
  nom_fichier?: string | null;
  page_debut?: number | null;
  page_fin?: number | null;
  section?: string | null;
  citation?: string | null;
  score?: number | null;
  /** Adresse de la page officielle d'origine (champ à ajouter côté Backend). */
  url_officielle?: string | null;
}

export interface ChatReplyPayload {
  reponse?: {
    id?: number;
    role?: string;
    contenu?: string;
    content?: string;
  };
  contenu?: string;
  sources?: SourceItem[];
  /** false : aucune source officielle fiable n'a été trouvée pour cette réponse. */
  source_fiable_trouvee?: boolean;
  /** Champ facultatif si le Backend signale explicitement une demande de précision. */
  demande_precision?: boolean;
  /** true : la réponse a été coupée par la limite de longueur. */
  tronquee?: boolean;
}

export function extractReplyText(payload: ChatReplyPayload): string {
  return (
    payload.reponse?.contenu ??
    payload.reponse?.content ??
    payload.contenu ??
    ""
  ).trim();
}

export function messageText(message: ChatMessageItem): string {
  return (message.contenu ?? message.content ?? "").trim();
}

/* ------------------------------------------------------------------ stockage local */

export function getStoredGuestConversations(): ConversationItem[] {
  try {
    const raw = readStorage(STORAGE_KEYS.guestConversations);
    return raw ? (JSON.parse(raw) as ConversationItem[]) : [];
  } catch {
    return [];
  }
}

function saveStoredGuestConversations(items: ConversationItem[]): void {
  writeStorage(STORAGE_KEYS.guestConversations, JSON.stringify(items));
}

export function clearStoredGuestConversations(): void {
  writeStorage(STORAGE_KEYS.guestConversations, null);
}

export function getActiveConversationId(): number | null {
  const raw = readStorage(STORAGE_KEYS.activeConversation);
  const id = raw ? Number(raw) : NaN;
  return Number.isInteger(id) ? id : null;
}

export function setActiveConversationId(id: number | null): void {
  writeStorage(STORAGE_KEYS.activeConversation, id === null ? null : String(id));
}

/* Le Backend ne renvoie pas de titre de conversation : on garde la première question dans le navigateur. */
const TITRES_KEY = "smartcampus_conversation_titles";

function lireTitres(): Record<string, string> {
  try {
    const raw = readStorage(TITRES_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string>) : {};
  } catch {
    return {};
  }
}

export function getLocalTitle(id: number): string | null {
  return lireTitres()[String(id)] ?? null;
}

export function setLocalTitle(id: number, titre: string): void {
  const titres = lireTitres();
  titres[String(id)] = titre.slice(0, 48);
  writeStorage(TITRES_KEY, JSON.stringify(titres));
}

/* ------------------------------------------------------------------ appels API */

/** Vrai si un jeton de compte est présent (candidat ou responsable). */
export function estConnecteAvecCompte(): boolean {
  return Boolean(getAccessToken());
}

/**
 * Les routes /me/conversations/... du Backend sont réservées au rôle candidat. Un responsable connecté
 * discute donc comme un visiteur (session visiteur), même s'il possède un jeton de compte.
 */
export function utiliseRoutesCompte(): boolean {
  return Boolean(getAccessToken()) && readStorage(STORAGE_KEYS.role) !== "responsable";
}

/** Conversations du compte connecté, ou celles de la session visiteur (mémorisées dans le navigateur). */
export async function listConversations(): Promise<ConversationItem[]> {
  if (utiliseRoutesCompte()) {
    return authFetch<ConversationItem[]>("/me/conversations");
  }
  return getStoredGuestConversations();
}

export async function createConversation(langue?: string): Promise<ConversationItem> {
  const body = JSON.stringify(langue ? { langue } : {});
  const isAuth = utiliseRoutesCompte();

  if (isAuth) {
    const created = await authFetch<ConversationItem>("/conversations", {
      method: "POST",
      body,
    });
    if (created?.id) setActiveConversationId(created.id);
    return created;
  }

  await ensureSession();
  const created = await apiFetch<ConversationItem>("/conversations", {
    method: "POST",
    body,
  });

  if (created?.id) {
    const others = getStoredGuestConversations().filter((c) => c.id !== created.id);
    saveStoredGuestConversations([created, ...others]);
    setActiveConversationId(created.id);
  }
  return created;
}

export async function getConversationMessages(
  conversationId: number
): Promise<ChatMessageItem[]> {
  if (utiliseRoutesCompte()) {
    try {
      return await authFetch<ChatMessageItem[]>(
        `/me/conversations/${conversationId}/messages?limite=100`
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 404 && getActiveConversationId() === conversationId) {
        setActiveConversationId(null);
      }
      throw error;
    }
  }

  await ensureSession();
  try {
    return await apiFetch<ChatMessageItem[]>(
      `/conversations/${conversationId}/messages?limite=100`
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && getActiveConversationId() === conversationId) {
      setActiveConversationId(null);
    }
    throw error;
  }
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

  if (utiliseRoutesCompte()) {
    try {
      return await authFetch<ChatReplyPayload>(
        `/me/conversations/${conversationId}/chat`,
        { method: "POST", body }
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 404 && getActiveConversationId() === conversationId) {
        setActiveConversationId(null);
      }
      throw error;
    }
  }

  await ensureSession();
  try {
    return await apiFetch<ChatReplyPayload>(`/conversations/${conversationId}/chat`, {
      method: "POST",
      body,
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && getActiveConversationId() === conversationId) {
      setActiveConversationId(null);
    }
    throw error;
  }
}

export async function resetConversationMemory(conversationId: number): Promise<void> {
  if (utiliseRoutesCompte()) {
    await authFetch(`/conversations/${conversationId}/memoire`, { method: "DELETE" });
    return;
  }
  await ensureSession();
  await apiFetch(`/conversations/${conversationId}/memoire`, { method: "DELETE" });
}
