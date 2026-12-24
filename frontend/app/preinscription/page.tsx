import type { Metadata } from "next";
import { Suspense } from "react";
import { CandidatGuard } from "@/src/components/auth/CandidatGuard";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { PreinscriptionForm } from "@/src/components/preinscription/PreinscriptionForm";

export const metadata: Metadata = { title: "Préinscription · SmartCampus" };

type Props = { searchParams: Promise<{ formation?: string | string[] }> };

// Avec les Cache Components, searchParams ne se lit que dans un <Suspense>.
async function Formulaire({ searchParams }: Props) {
  const { formation } = await searchParams;
  return <PreinscriptionForm formationInitiale={typeof formation === "string" ? formation : undefined} />;
}

export default function PreinscriptionPage({ searchParams }: Props) {
  return (
    <CatalogueShell
      actif="preinscription"
      titre="Préinscription"
      intro="Choisissez votre formation, renseignez les informations obligatoires, puis vérifiez le récapitulatif avant de soumettre votre demande."
    >
      <Suspense fallback={<p className="sc-cat-state">Chargement du formulaire…</p>}>
        <CandidatGuard>
          <Formulaire searchParams={searchParams} />
        </CandidatGuard>
      </Suspense>
    </CatalogueShell>
  );
}