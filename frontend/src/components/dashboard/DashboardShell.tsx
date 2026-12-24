"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { BotAvatar } from "@/src/components/ui/Avatar";
import { StarMark } from "@/src/components/ui/StarMark";

type Actif = "documents" | "suivi";
type Props = { actif: Actif; titre: string; intro?: string; children: ReactNode };

const LIENS: { id: Actif; href: string; label: string }[] = [
  { id: "documents", href: "/dashboard/documents", label: "Documents officiels" },
  { id: "suivi", href: "/dashboard/suivi", label: "Suivi du traitement" },
];

/** Cadre de l'espace responsable : même fenêtre, même en-tête et même menu que le catalogue. */
export function DashboardShell({ actif, titre, intro, children }: Props) {
  const [railOpen, setRailOpen] = useState(false);

  return (
    <div className="sc-stage">
      <div className="sc-frame">
        <header className="sc-frame-head">
          <button type="button" className="sc-menu" onClick={() => setRailOpen(true)} aria-label="Ouvrir le menu">
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" focusable="false">
              <path d="M2 5h14M2 9h14M2 13h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
          <div className="sc-brand">
            <BotAvatar large />
            <div>
              <p className="sc-brand-name">SmartCampus, assistant d&apos;orientation</p>
              <p className="sc-brand-sub">Espace responsable</p>
            </div>
          </div>
          <StarMark size={150} outline className="sc-head-star" />
        </header>

        <div className="sc-frame-body">
          <div className="sc-scrim" data-open={railOpen} onClick={() => setRailOpen(false)} aria-hidden="true" />
          <nav className="sc-rail" data-open={railOpen} aria-label="Espace responsable">
            <Link href="/" className="sc-btn sc-btn-primary sc-new">
              Retour à l&apos;assistant
            </Link>
            <div className="sc-rail-scroll">
              <h2 className="sc-rail-heading">Documents</h2>
              <ul className="sc-shortcuts">
                {LIENS.map((l) => (
                  <li key={l.id}>
                    <Link
                      href={l.href}
                      aria-current={actif === l.id ? "page" : undefined}
                      onClick={() => setRailOpen(false)}
                    >
                      {l.label}
                    </Link>
                  </li>
                ))}
              </ul>
              <h2 className="sc-rail-heading">Gestion</h2>
              <ul className="sc-shortcuts">
                <li>
                  <Link href="/backoffice" onClick={() => setRailOpen(false)}>
                    Gestion académique
                  </Link>
                </li>
              </ul>
            </div>
          </nav>

          <main className="sc-main">
            <div className="sc-scroll">
              <div className="sc-cat-main sc-dash-main">
                <h1 className="sc-cat-title">{titre}</h1>
                {intro && <p className="sc-cat-intro">{intro}</p>}
                {children}
              </div>
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
