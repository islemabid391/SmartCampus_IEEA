import type { Metadata } from "next";
import { Suspense } from "react";
import { CandidatGuard } from "@/src/components/auth/CandidatGuard";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { RendezVousPicker } from "@/src/components/rendezvous/RendezVousPicker";

export const metadata: Metadata = { title: "Prendre rendez-vous · SmartCampus" };

type Props = { searchParams: Promise<{ preinscription?: string | string[] }> };

// Avec les Cache Components, searchParams ne se lit que dans un <Suspense>.
async function Choix({ searchParams }: Props) {
  const { preinscription } = await searchParams;
  return <RendezVousPicker preinscriptionInitiale={typeof preinscription === "string" ? preinscription : undefined} />;
}

export default function RendezVousPage({ searchParams }: Props) {
  return (
    <CatalogueShell
      actif="rendez-vous"
      titre="Prendre rendez-vous"
      intro="Votre préinscription est soumise : choisissez un créneau libre pour votre entretien avec le service des admissions."
    >
      <Suspense fallback={<p className="sc-cat-state">Chargement des créneaux…</p>}>
        <CandidatGuard>
          <Choix searchParams={searchParams} />
        </CandidatGuard>
      </Suspense>
    </CatalogueShell>
  );
}