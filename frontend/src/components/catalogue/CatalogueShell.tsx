import Link from "next/link";
import type { ReactNode } from "react";
import { StarMark } from "@/src/components/ui/StarMark";

type Props = { actif: "formations" | "tarifs" | "orientation"; titre: string; intro?: string; children: ReactNode };

/** Cadre commun des pages publiques du catalogue. */
export function CatalogueShell({ actif, titre, intro, children }: Props) {
  return (
    <div className="sc-cat">
      <header className="sc-cat-head">
        <Link href="/" className="sc-cat-brand">
          <StarMark size={22} />
          <span>SmartCampus</span>
        </Link>
        <nav className="sc-cat-nav" aria-label="Catalogue">
          <Link href="/">Assistant</Link>
          <Link href="/formations" aria-current={actif === "formations" ? "page" : undefined}>
            Formations
          </Link>
          <Link href="/orientation" aria-current={actif === "orientation" ? "page" : undefined}>
            Orientation
          </Link>
          <Link href="/tarifs" aria-current={actif === "tarifs" ? "page" : undefined}>
            Tarifs
          </Link>
        </nav>
      </header>
      <main className="sc-cat-main">
        <h1 className="sc-cat-title">{titre}</h1>
        {intro && <p className="sc-cat-intro">{intro}</p>}
        {children}
      </main>
    </div>
  );
}
