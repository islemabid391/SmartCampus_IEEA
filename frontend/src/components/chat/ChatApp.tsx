"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";
import type { AuthMode } from "@/src/components/auth/AuthFlow";
import { StarMark } from "@/src/components/ui/StarMark";
import { BotAvatar, initialeDe } from "@/src/components/ui/Avatar";
import { Composer } from "./Composer";
import { Sidebar } from "./Sidebar";
import { SourcePanel } from "./SourcePanel";
import { Transcript } from "./Transcript";
import { useChat } from "./useChat";

export function ChatApp() {
  const { user, authVersion, flash, dismissFlash, openAuth, logoutUser } = useAuth();
  const chat = useChat(authVersion);

  const [railOpen, setRailOpen] = useState(false);
  const [activeSource, setActiveSource] = useState<{ turnId: string; index: number } | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const selectedSource = useMemo(() => {
    if (!activeSource) return null;
    const turn = chat.turns.find((t) => t.id === activeSource.turnId);
    return turn?.sources?.[activeSource.index] ?? null;
  }, [activeSource, chat.turns]);

  const last = chat.turns[chat.turns.length - 1];
  const attendUnePrecision = Boolean(last?.role === "assistant" && last.precision);

  // Fait défiler jusqu'au dernier message à chaque nouvel échange.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.turns.length, last?.status]);

  // Après une demande de précision, le curseur revient dans la zone de saisie.
  useEffect(() => {
    if (attendUnePrecision) textareaRef.current?.focus();
  }, [attendUnePrecision]);

  // Le message de confirmation (connexion, association) disparaît seul.
  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(dismissFlash, 7000);
    return () => window.clearTimeout(timer);
  }, [flash, dismissFlash]);

  function auth(mode: AuthMode, reason?: string) {
    setRailOpen(false);
    openAuth({ mode, reason });
  }

  return (
    <div className="sc-stage">
      <div className="sc-frame" data-panel={selectedSource ? "open" : "closed"}>
        <header className="sc-frame-head">
          <button type="button" className="sc-menu" onClick={() => setRailOpen(true)} aria-label="Ouvrir la liste des conversations">
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" focusable="false">
              <path d="M2 5h14M2 9h14M2 13h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
          <div className="sc-brand">
            <BotAvatar large />
            <div>
              <h1 className="sc-brand-name">SmartCampus, assistant d&apos;orientation</h1>
              <p className="sc-brand-sub">
                <span className="sc-dot" data-online={chat.online} aria-hidden="true" />
                {chat.online ? "En ligne" : "Hors ligne"}
                <span className="sc-brand-group">, groupe NAU</span>
              </p>
            </div>
          </div>
          <StarMark size={150} outline className="sc-head-star" />
        </header>

        <div className="sc-frame-body">
          <Sidebar
            open={railOpen}
            conversations={chat.conversations}
            activeId={chat.activeId}
            user={user}
            disabled={chat.sending || !chat.online}
            onClose={() => setRailOpen(false)}
            onSelect={(id) => {
              setRailOpen(false);
              setActiveSource(null);
              void chat.openConversation(id);
            }}
            onNew={() => {
              setRailOpen(false);
              setActiveSource(null);
              chat.startNew();
              textareaRef.current?.focus();
            }}
            onShortcut={(question) => {
              setRailOpen(false);
              void chat.send(question);
            }}
            onSignIn={() => auth("signin")}
            onSignUp={() => auth("signup")}
            onLogout={logoutUser}
          />

          <main className="sc-main">
            {!chat.online && (
              <div className="sc-banner sc-banner-error" role="alert">
                <p>Le serveur ne répond pas. Vos messages ne peuvent pas être envoyés pour le moment.</p>
                <button type="button" className="sc-btn sc-btn-line" onClick={() => void chat.reload()}>
                  Réessayer
                </button>
              </div>
            )}

            {flash && (
              <div className="sc-banner sc-banner-ok" role="status">
                <p>{flash}</p>
                <button type="button" className="sc-icon-btn" onClick={dismissFlash} aria-label="Masquer le message">
                  ×
                </button>
              </div>
            )}

            <div className="sc-scroll">
              <Transcript
                turns={chat.turns}
                booting={chat.booting}
                user={user}
                initial={initialeDe(user)}
                activeSource={activeSource}
                onSuggest={(text) => void chat.send(text)}
                onOpenSource={(turnId, index) =>
                  setActiveSource((cur) => (cur?.turnId === turnId && cur.index === index ? null : { turnId, index }))
                }
                onRetry={chat.retry}
                onNew={() => {
                  setActiveSource(null);
                  chat.startNew();
                }}
                onAuth={auth}
              />
              <div ref={endRef} />
            </div>

            <div className="sc-dock">
              <Composer
                textareaRef={textareaRef}
                disabled={chat.sending || !chat.online}
                placeholder={attendUnePrecision ? "Répondez à la question de l'assistant…" : "Posez votre question sur votre orientation…"}
                onSend={chat.send}
              />
              <p className="sc-disclaimer">
                Assistant virtuel appuyé sur les documents officiels. Il ne remplace pas la décision de l&apos;établissement.
              </p>
            </div>
          </main>
        </div>

        {selectedSource && <SourcePanel source={selectedSource} onClose={() => setActiveSource(null)} />}
      </div>
    </div>
  );
}
