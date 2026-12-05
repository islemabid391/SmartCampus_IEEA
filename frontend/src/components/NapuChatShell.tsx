"use client";

import React, { useEffect, useRef, useState } from "react";
import { checkBackendHealth } from "@/src/lib/api";
import {
  getAccessToken,
  getMe,
  login,
  logout,
  register,
  UtilisateurProfil,
} from "@/src/lib/auth";
import {
  clearStoredGuestConversations,
  ConversationItem,
  createConversation,
  ensureVisitorSession,
  getConversationMessages,
  listConversations,
  rattacherSessionAuCompte,
  resetConversationMemory,
  sendChatMessage,
} from "@/src/lib/conversation";

interface DisplayMsg {
  id: string;
  role: "user" | "assistant";
  text: string;
  pending?: boolean;
}

export default function NapuChatShell() {
  const [user, setUser] = useState<UtilisateurProfil | null>(null);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<DisplayMsg[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [online, setOnline] = useState(true);

  // Modale Sign in / Sign up
  const [authModalMode, setAuthModalMode] = useState<"signin" | "signup" | null>(
    null
  );
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authNom, setAuthNom] = useState("");
  const [authPrenom, setAuthPrenom] = useState("");
  const [authRgpd, setAuthRgpd] = useState(true);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const stageEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    stageEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function refreshUserAndConversations() {
    await ensureVisitorSession();

    if (getAccessToken()) {
      try {
        const profile = await getMe();
        setUser(profile);
      } catch {
        logout();
        setUser(null);
      }
    } else {
      setUser(null);
    }

    const convs = await listConversations();
    setConversations(convs);

    if (convs.length > 0) {
      const firstId = convs[0].id;
      setActiveId(firstId);
      const history = await getConversationMessages(firstId);
      setMessages(
        history
          .filter((m) => m.role === "user" || m.role === "assistant")
          .map((m, idx) => ({
            id: String(m.id ?? `${firstId}-${idx}`),
            role: m.role as "user" | "assistant",
            text: m.contenu || m.content || "",
          }))
      );
    } else {
      setActiveId(null);
      setMessages([]);
    }
  }

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        await checkBackendHealth();
        if (mounted) setOnline(true);
      } catch {
        if (mounted) setOnline(false);
      }
      if (mounted) {
        await refreshUserAndConversations();
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  async function handleSelectConversation(id: number) {
    setActiveId(id);
    setSidebarOpen(false);
    const history = await getConversationMessages(id);
    setMessages(
      history
        .filter((m) => m.role === "user" || m.role === "assistant")
        .map((m, idx) => ({
          id: String(m.id ?? `${id}-${idx}`),
          role: m.role as "user" | "assistant",
          text: m.contenu || m.content || "",
        }))
    );
  }

  async function handleNewConversation() {
    setSidebarOpen(false);
    try {
      const created = await createConversation();
      if (created?.id) {
        setConversations((prev) => [
          created,
          ...prev.filter((c) => c.id !== created.id),
        ]);
        setActiveId(created.id);
      } else {
        setActiveId(null);
      }
      setMessages([]);
    } catch {
      setActiveId(null);
      setMessages([]);
    }
  }

  async function handleClearThread() {
    if (activeId !== null) {
      await resetConversationMemory(activeId);
    }
    setActiveId(null);
    setMessages([]);
  }

  async function handleSend(rawText?: string) {
    const question = (rawText ?? input).trim();
    if (!question || sending) return;

    setSending(true);
    if (!rawText) setInput("");
    setSidebarOpen(false);

    const userMsgId = `u-${Date.now()}`;
    const pendingId = `a-${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", text: question },
      {
        id: pendingId,
        role: "assistant",
        text: "Réflexion en cours…",
        pending: true,
      },
    ]);

    try {
      let convId = activeId;
      if (convId === null) {
        const created = await createConversation();
        if (created?.id) {
          convId = created.id;
          setActiveId(created.id);
          setConversations((prev) => [
            created,
            ...prev.filter((c) => c.id !== created.id),
          ]);
        }
      }

      if (convId === null) {
        throw new Error("Impossible de créer une discussion.");
      }

      const payload = await sendChatMessage(convId, question);
      const replyText =
        payload?.reponse?.contenu ||
        payload?.reponse?.content ||
        payload?.contenu ||
        "Réponse reçue.";

      setMessages((prev) =>
        prev.map((m) =>
          m.id === pendingId ? { ...m, text: replyText, pending: false } : m
        )
      );
    } catch (err) {
      const errText =
        err instanceof Error
          ? err.message
          : "Impossible de joindre le serveur.";
      setMessages((prev) =>
        prev.map((m) =>
          m.id === pendingId ? { ...m, text: errText, pending: false } : m
        )
      );
    } finally {
      setSending(false);
    }
  }

  function openAuthModal(mode: "signin" | "signup") {
    setAuthError(null);
    setAuthModalMode(mode);
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (authLoading) return;
    setAuthLoading(true);
    setAuthError(null);

    try {
      if (authModalMode === "signin") {
        await login(authEmail.trim(), authPassword);
      } else {
        if (!authRgpd) {
          throw new Error("Veuillez accepter la politique de confidentialité.");
        }
        await register({
          email: authEmail.trim(),
          mot_de_passe: authPassword,
          nom: authNom.trim(),
          prenom: authPrenom.trim(),
          consentement_rgpd: authRgpd,
        });
      }

      await rattacherSessionAuCompte();
      clearStoredGuestConversations();
      setAuthModalMode(null);
      setAuthPassword("");
      await refreshUserAndConversations();
    } catch (err) {
      setAuthError(
        err instanceof Error ? err.message : "Échec de l'authentification."
      );
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleLogout() {
    logout();
    setUser(null);
    setActiveId(null);
    setMessages([]);
    await refreshUserAndConversations();
  }

  const displayName = user
    ? `${user.prenom} ${user.nom}`.trim() || user.email
    : "Guest";

  const avatarInitials = user
    ? `${user.prenom?.[0] || ""}${user.nom?.[0] || ""}`.toUpperCase() || "U"
    : "G";

  return (
    <div className="napu-shell">
      {/* Barre latérale gauche */}
      <aside className={`napu-sidebar ${sidebarOpen ? "is-open" : ""}`}>
        <div className="napu-brand">
          <div className="napu-brand-badge" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              width="20"
              height="20"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
            >
              <path d="M12 3L2 8l10 5 10-5-10-5z" />
              <path d="M6 10.5v5.5c0 2 2.7 4 6 4s6-2 6-4v-5.5" />
            </svg>
          </div>
          <div>
            <div className="napu-brand-name">SmartCampus AI</div>
            <div className="napu-brand-sub">IIT · ISB · ISA</div>
          </div>
        </div>

        <button
          type="button"
          className="napu-new-btn"
          onClick={handleNewConversation}
        >
          <svg
            viewBox="0 0 24 24"
            width="17"
            height="17"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>Nouvelle discussion</span>
        </button>

        <div className="napu-grow">
          <div className="napu-section-title">Historique</div>
          <ul className="napu-conv-list">
            {conversations.length === 0 ? (
              <li className="napu-conv-empty">Aucune discussion</li>
            ) : (
              conversations.map((c, idx) => (
                <li key={c.id}>
                  <button
                    type="button"
                    className={`napu-conv-btn ${
                      activeId === c.id ? "active" : ""
                    }`}
                    onClick={() => handleSelectConversation(c.id)}
                  >
                    <svg
                      viewBox="0 0 24 24"
                      width="15"
                      height="15"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                    >
                      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                    </svg>
                    <span>{c.titre || `Discussion #${c.id ?? idx + 1}`}</span>
                  </button>
                </li>
              ))
            )}
          </ul>
        </div>

        {/* Bloc utilisateur en bas à gauche : User + Déconnexion OU Guest + Sign in / Sign up */}
        <div className="napu-user-footer">
          <div className="napu-user-row">
            <div
              className={`napu-user-avatar ${user ? "is-auth" : "is-guest"}`}
            >
              {avatarInitials}
            </div>
            <div className="napu-user-info">
              <div className="napu-user-name">{displayName}</div>
              <div className="napu-user-status">
                <span className={`napu-led ${online ? "is-on" : "is-off"}`} />
                {user ? user.email : "Mode invité"}
              </div>
            </div>
          </div>

          {user ? (
            <button
              type="button"
              className="napu-logout-btn"
              onClick={handleLogout}
            >
              <svg
                viewBox="0 0 24 24"
                width="15"
                height="15"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
              <span>Déconnexion</span>
            </button>
          ) : (
            <div className="napu-auth-btns">
              <button
                type="button"
                className="napu-btn-signin"
                onClick={() => openAuthModal("signin")}
              >
                Sign in
              </button>
              <button
                type="button"
                className="napu-btn-signup"
                onClick={() => openAuthModal("signup")}
              >
                Sign up
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Zone de conversation principale */}
      <main className="napu-main">
        <header className="napu-topbar">
          <div className="napu-topbar-left">
            <button
              type="button"
              className="napu-icon-btn napu-mobile-only"
              onClick={() => setSidebarOpen((v) => !v)}
              aria-label="Menu"
            >
              <svg
                viewBox="0 0 24 24"
                width="19"
                height="19"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M3 6h18M3 12h18M3 18h18" />
              </svg>
            </button>
            <h1 className="napu-page-title">Assistant Académique</h1>
            <span className="napu-tag">IIT · ISB · ISA</span>
          </div>
        </header>

        <section className="napu-stage">
          {messages.length === 0 ? (
            <div className="napu-welcome">
              <div className="napu-welcome-icon" aria-hidden="true">
                <svg
                  viewBox="0 0 24 24"
                  width="26"
                  height="26"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                >
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
              </div>
              <h2>Comment puis-je vous aider ?</h2>
              <p>
                Posez vos questions sur les filières, conditions d&apos;admission
                et frais de scolarité à l&apos;IIT, l&apos;ISB ou l&apos;ISA.
              </p>
            </div>
          ) : (
            <div className="napu-thread">
              {messages.map((m) => (
                <div key={m.id} className={`napu-msg-row ${m.role}`}>
                  <div className="napu-msg-avatar">
                    {m.role === "assistant" ? "AI" : avatarInitials}
                  </div>
                  <div className={`napu-bubble ${m.pending ? "is-pending" : ""}`}>
                    {m.text}
                  </div>
                </div>
              ))}
              <div ref={stageEndRef} />
            </div>
          )}
        </section>

        <footer className="napu-composer-area">
          <form
            className="napu-composer"
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
          >
            <textarea
              rows={1}
              className="napu-textarea"
              placeholder="Écrivez votre message…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
            />
            <button
              type="submit"
              className="napu-send-btn"
              disabled={sending || !input.trim()}
              aria-label="Envoyer"
            >
              <svg
                viewBox="0 0 24 24"
                width="18"
                height="18"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path d="M22 2L11 13" />
                <path d="M22 2l-7 20-4-9-9-4 20-7z" />
              </svg>
            </button>
          </form>
        </footer>
      </main>

      {/* Modale Sign in / Sign up */}
      {authModalMode && (
        <div
          className="napu-modal-backdrop"
          onClick={() => setAuthModalMode(null)}
        >
          <div className="napu-modal" onClick={(e) => e.stopPropagation()}>
            <div className="napu-modal-head">
              <h3>
                {authModalMode === "signin"
                  ? "Connexion (Sign in)"
                  : "Créer un compte (Sign up)"}
              </h3>
              <button
                type="button"
                className="napu-modal-close"
                onClick={() => setAuthModalMode(null)}
              >
                ✕
              </button>
            </div>

            <div className="napu-modal-tabs">
              <button
                type="button"
                className={authModalMode === "signin" ? "active" : ""}
                onClick={() => openAuthModal("signin")}
              >
                Sign in
              </button>
              <button
                type="button"
                className={authModalMode === "signup" ? "active" : ""}
                onClick={() => openAuthModal("signup")}
              >
                Sign up
              </button>
            </div>

            <form className="napu-auth-form" onSubmit={handleAuthSubmit}>
              {authModalMode === "signup" && (
                <div className="napu-form-grid">
                  <label className="napu-field">
                    <span>Prénom</span>
                    <input
                      type="text"
                      required
                      value={authPrenom}
                      onChange={(e) => setAuthPrenom(e.target.value)}
                      placeholder="Amal"
                    />
                  </label>
                  <label className="napu-field">
                    <span>Nom</span>
                    <input
                      type="text"
                      required
                      value={authNom}
                      onChange={(e) => setAuthNom(e.target.value)}
                      placeholder="Regaieg"
                    />
                  </label>
                </div>
              )}

              <label className="napu-field">
                <span>Email</span>
                <input
                  type="email"
                  required
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  placeholder="etudiant@iit.ens.tn"
                />
              </label>

              <label className="napu-field">
                <span>Mot de passe</span>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </label>

              {authModalMode === "signup" && (
                <label className="napu-checkbox">
                  <input
                    type="checkbox"
                    checked={authRgpd}
                    onChange={(e) => setAuthRgpd(e.target.checked)}
                  />
                  <span>
                    J&apos;accepte le traitement de mes données pour le suivi de
                    mon orientation (RGPD).
                  </span>
                </label>
              )}

              {authError && <div className="napu-auth-error">{authError}</div>}

              <button
                type="submit"
                className="napu-auth-submit"
                disabled={authLoading}
              >
                {authLoading
                  ? "Veuillez patienter…"
                  : authModalMode === "signin"
                  ? "Se connecter"
                  : "S'inscrire"}
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}