// frontend/src/components/backoffice/BackofficeShell.tsx
"use client";

import type { ReactNode } from "react";

export type BackofficeTab =
  | "formations"
  | "tarifs"
  | "candidats"
  | "creneaux"
  | "documents";

interface BackofficeShellProps {
  activeTab: BackofficeTab;
  onTabChange: (tab: BackofficeTab) => void;
  online: boolean | null;
  userLabel: string;
  children: ReactNode;
}

const TABS: { id: BackofficeTab; label: string }[] = [
  { id: "formations", label: "Formations & conditions" },
  { id: "tarifs", label: "Tarifs & validité" },
  { id: "candidats", label: "Suivi candidats" },
  { id: "creneaux", label: "Créneaux RDV" },
  { id: "documents", label: "Documents & RAG" },
];

export function BackofficeShell({
  activeTab,
  onTabChange,
  online,
  userLabel,
  children,
}: BackofficeShellProps) {
  function handleLogout() {
    if (typeof window !== "undefined") {
      window.localStorage.removeItem("smartcampus_access_token");
      window.localStorage.removeItem("smartcampus_refresh_token");
      window.sessionStorage.clear();
      window.location.replace("/");
    }
  }

  return (
    <div className="bo-stage">
      <div className="bo-frame">
        <header className="bo-header">
          <div className="bo-brand">
            <span className="bo-logo" aria-hidden="true">SC</span>
            <div>
              <h1 className="bo-title">SmartCampus — Gestion académique &amp; candidats</h1>
              <p className="bo-subtitle">
                <span className={`bo-dot ${online ? "is-online" : ""}`} />
                {online === null ? "Vérification…" : online ? "En ligne" : "Hors ligne"}
                {" · groupe NAU · "}
                <strong>{userLabel}</strong>
              </p>
            </div>
          </div>

          <button type="button" className="bo-logout-btn" onClick={handleLogout}>
            Se déconnecter
          </button>
        </header>

        <nav className="bo-tabs" aria-label="Sections du backoffice">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => onTabChange(t.id)}
              className={`bo-tab ${activeTab === t.id ? "is-active" : ""}`}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <main className="bo-content">{children}</main>
      </div>
    </div>
  );
}
