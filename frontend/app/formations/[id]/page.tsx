import type { Metadata } from "next";
import { Suspense } from "react";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { FormationFiche } from "@/src/components/catalogue/FormationFiche";

export const metadata: Metadata = { title: "Fiche formation · SmartCampus" };

type Props = { params: Promise<{ id: string }> };

// Avec les Cache Components, params ne se lit que dans un <Suspense>.
async function Fiche({ params }: Props) {
  const { id } = await params;
  return <FormationFiche id={id} />;
}

export default function FormationPage({ params }: Props) {
  return (
    <CatalogueShell actif="formations" titre="Fiche formation">
      <Suspense fallback={<p className="sc-cat-state">Chargement de la formation…</p>}>
        <Fiche params={params} />
      </Suspense>
    </CatalogueShell>
  );
}
