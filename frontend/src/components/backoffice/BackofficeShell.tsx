// frontend/src/components/backoffice/BackofficeShell.tsx
"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";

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
  const router = useRouter();
  const { logoutUser } = useAuth();

  // Même déconnexion que le reste de l'application (jeton, rôle et conversations locales effacés).
  function handleLogout() {
    logoutUser();
    router.replace("/");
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

          <nav className="bo-header-actions" aria-label="Navigation">
            <Link href="/" className="bo-logout-btn">
              Retour à l&apos;assistant
            </Link>
            <Link href="/dashboard/documents" className="bo-logout-btn">
              Documents officiels
            </Link>
            <button type="button" className="bo-logout-btn" onClick={handleLogout}>
              Se déconnecter
            </button>
          </nav>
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
