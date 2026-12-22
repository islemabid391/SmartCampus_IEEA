import type { ReactNode } from "react";

export type Ton = "ok" | "attente" | "cours" | "erreur" | "neutre";

/** Pastille de statut : la couleur dépend du ton, jamais du texte seul (le libellé reste lisible). */
export function Badge({ ton, children }: { ton: Ton; children: ReactNode }) {
  return (
    <span className="sc-dash-badge" data-ton={ton}>
      {children}
    </span>
  );
}
