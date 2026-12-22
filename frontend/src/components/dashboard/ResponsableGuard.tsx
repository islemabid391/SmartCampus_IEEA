"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";
import { Chargement } from "@/src/components/catalogue/Etats";

/** N'affiche son contenu qu'à un responsable connecté ; sinon invite à se connecter ou explique le refus. */
export function ResponsableGuard({ children }: { children: ReactNode }) {
  const { user, ready, openAuth } = useAuth();

  if (!ready) return <Chargement texte="Vérification de votre accès…" />;

  if (!user) {
    return (
      <div className="sc-notice sc-dash-notice" role="status">
        <p className="sc-notice-title">Connexion requise</p>
        <p>Connectez-vous avec un compte responsable pour accéder à cet espace.</p>
        <div className="sc-actions">
          <button
            type="button"
            className="sc-btn sc-btn-primary"
            onClick={() => openAuth({ mode: "signin", reason: "Cet espace est réservé aux responsables." })}
          >
            Se connecter
          </button>
          <Link href="/" className="sc-btn sc-btn-line">
            Retour à l&apos;assistant
          </Link>
        </div>
      </div>
    );
  }

  if (user.role !== "responsable") {
    return (
      <div className="sc-notice sc-notice-error" role="alert">
        <p className="sc-notice-title">Accès refusé</p>
        <p>Cet espace est réservé aux responsables. Votre compte n&apos;a pas cette autorisation.</p>
        <div className="sc-actions">
          <Link href="/" className="sc-btn sc-btn-line">
            Retour à l&apos;assistant
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
