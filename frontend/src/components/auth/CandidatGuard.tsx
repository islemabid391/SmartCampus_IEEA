"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";

/**
 * Démarches réservées aux candidats (préinscription, rendez-vous).
 * Un visiteur peut commencer (la connexion est demandée au moment d'envoyer) ;
 * un responsable connecté voit un refus explicite plutôt qu'une erreur 403 de l'API.
 */
export function CandidatGuard({ children }: { children: ReactNode }) {
  const { user } = useAuth();

  if (user && user.role && user.role !== "candidat") {
    return (
      <div className="sc-notice sc-notice-error" role="alert">
        <p className="sc-notice-title">Démarche réservée aux candidats</p>
        <p>
          Vous êtes connecté avec un compte {user.role === "responsable" ? "responsable" : user.role}. Pour tester
          cette démarche, connectez-vous avec un compte candidat.
        </p>
        <div className="sc-actions">
          {user.role === "responsable" && (
            <Link href="/dashboard/documents" className="sc-btn sc-btn-primary">
              Aller à l&apos;espace responsable
            </Link>
          )}
          <Link href="/" className="sc-btn sc-btn-line">
            Retour à l&apos;assistant
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
