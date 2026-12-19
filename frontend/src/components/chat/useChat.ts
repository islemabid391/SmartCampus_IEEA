"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, checkBackendHealth } from "@/src/lib/api";
import {
  clearStoredGuestConversations,
  createConversation,
  extractReplyText,
  getActiveConversationId,
  getConversationMessages,
  listConversations,
  messageText,
  sendChatMessage,
  setActiveConversationId,
  setLocalTitle,
  type ChatMessageItem,
  type ChatReplyPayload,
  type ConversationItem,
  type SourceItem,
} from "@/src/lib/conversation";
import { expliquerErreur, type ErreurAffichee } from "@/src/lib/erreurs";
import { detecterDemarche, detecterPrecision } from "@/src/lib/precision";
import { getAccessToken } from "@/src/lib/auth";
import { clearToken } from "@/src/lib/session";

export type Turn = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: "sent" | "pending" | "error";
  sources?: SourceItem[];
  /** false : le Backend n'a trouvé aucune source officielle fiable ; undefined : information inconnue. */
  sourceFiable?: boolean;
  precision?: boolean;
  demarche?: boolean;
  /** La réponse a été coupée par la limite de longueur. */
  tronquee?: boolean;
  erreur?: ErreurAffichee;
  retryText?: string;
};

const SESSION_PERDUE = [401, 403, 404];

function toTurns(history: ChatMessageItem[]): Turn[] {
  return history
    .filter((m) => m.role === "user" || m.role === "assistant")
    .map((m, index) => ({
      id: `h-${m.id ?? index}`,
      role: m.role as "user" | "assistant",
      text: messageText(m),
      status: "sent" as const,
    }))
    .filter((t) => t.text !== "");
}

export function useChat(authVersion: number) {
  const [online, setOnline] = useState(true);
  const [booting, setBooting] = useState(true);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sending, setSending] = useState(false);

  const activeRef = useRef<number | null>(null);
  const sendingRef = useRef(false);

  const select = useCallback((id: number | null) => {
    activeRef.current = id;
    setActiveId(id);
    setActiveConversationId(id);
  }, []);

  const purgeSessionVisiteur = useCallback(() => {
    clearStoredGuestConversations();
    clearToken();
  }, []);

  const openConversation = useCallback(
    async (id: number) => {
      try {
        const history = await getConversationMessages(id);
        select(id);
        setTurns(toTurns(history));
      } catch (error) {
        if (error instanceof ApiError && SESSION_PERDUE.includes(error.status) && !getAccessToken()) {
          purgeSessionVisiteur(); // session visiteur expirée : on repart proprement
        }
        select(null);
        setTurns([]);
        setConversations([]);
      }
    },
    [select, purgeSessionVisiteur]
  );

  const bootstrap = useCallback(async () => {
    setBooting(true);
    try {
      await checkBackendHealth();
      setOnline(true);
    } catch {
      setOnline(false);
      setBooting(false);
      return;
    }

    let list: ConversationItem[] = [];
    try {
      list = await listConversations();
    } catch {
      list = [];
    }
    setConversations(list);

    const wanted = activeRef.current ?? getActiveConversationId();
    const target = list.find((c) => c.id === wanted) ?? list[0];
    if (target) {
      await openConversation(target.id);
    } else {
      select(null);
      setTurns([]);
    }
    setBooting(false);
  }, [openConversation, select]);

  // Premier chargement, puis rechargement après connexion, déconnexion ou association.
  useEffect(() => {
    void bootstrap();
  }, [bootstrap, authVersion]);

  /** Ouvre une conversation neuve (et une session visiteur valide si besoin) et la rend active. */
  const ouvrirNouvelle = useCallback(
    async (question: string): Promise<number> => {
      const created = await createConversation();
      setLocalTitle(created.id, question);
      select(created.id);
      setConversations((prev) => [
        { ...created, titre: created.titre ?? question.slice(0, 48) },
        ...prev.filter((c) => c.id !== created.id),
      ]);
      return created.id;
    },
    [select]
  );

  /**
   * Envoie la question. Si la session visiteur ou la conversation n'existe plus côté serveur
   * (session expirée, base réinitialisée, jeton d'un autre navigateur), repart d'une session
   * propre et renvoie la question une seule fois, sans que le visiteur ait à intervenir.
   */
  const envoyerAvecReprise = useCallback(
    async (question: string): Promise<ChatReplyPayload> => {
      let conversationId = activeRef.current ?? (await ouvrirNouvelle(question));
      try {
        return await sendChatMessage(conversationId, question);
      } catch (error) {
        if (!(error instanceof ApiError) || ![401, 404].includes(error.status)) throw error;
        if (error.status === 401 && !getAccessToken()) {
          purgeSessionVisiteur();
          setConversations([]);
        }
        conversationId = await ouvrirNouvelle(question);
        return sendChatMessage(conversationId, question);
      }
    },
    [ouvrirNouvelle, purgeSessionVisiteur]
  );

  const send = useCallback(
    async (raw: string): Promise<void> => {
      const question = raw.trim();
      if (!question || sendingRef.current) return;
      sendingRef.current = true;
      setSending(true);

      const stamp = Date.now();
      const pendingId = `a-${stamp}`;
      setTurns((prev) => [
        ...prev,
        { id: `u-${stamp}`, role: "user", text: question, status: "sent" },
        { id: pendingId, role: "assistant", text: "", status: "pending" },
      ]);

      try {
        const payload = await envoyerAvecReprise(question);
        const text = extractReplyText(payload);
        if (!text) {
          throw new ApiError(502, "L'assistant n'a renvoyé aucune réponse.");
        }
        const sources = payload.sources ?? [];
        setTurns((prev) =>
          prev.map((t) =>
            t.id === pendingId
              ? {
                  ...t,
                  status: "sent",
                  text,
                  sources,
                  sourceFiable: payload.source_fiable_trouvee,
                  precision: detecterPrecision(payload, text, sources),
                  tronquee: payload.tronquee === true,
                  demarche: detecterDemarche(question),
                }
              : t
          )
        );
      } catch (error) {
        setTurns((prev) =>
          prev.map((t) =>
            t.id === pendingId
              ? { ...t, status: "error", erreur: expliquerErreur(error), retryText: question }
              : t
          )
        );
      } finally {
        sendingRef.current = false;
        setSending(false);
      }
    },
    [envoyerAvecReprise]
  );

  const retry = useCallback(
    (turnId: string) => {
      const failed = turns.find((t) => t.id === turnId);
      if (!failed?.retryText) return;
      const text = failed.retryText;
      setTurns((prev) => {
        const index = prev.findIndex((t) => t.id === turnId);
        return index <= 0 ? prev : [...prev.slice(0, index - 1), ...prev.slice(index + 1)];
      });
      void send(text);
    },
    [turns, send]
  );

  const startNew = useCallback(() => {
    select(null);
    setTurns([]);
  }, [select]);

  return {
    online,
    booting,
    conversations,
    activeId,
    turns,
    sending,
    send,
    retry,
    startNew,
    openConversation,
    reload: bootstrap,
  };
}
