import type { Metadata } from "next";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { FormationsList } from "@/src/components/catalogue/FormationsList";

export const metadata: Metadata = { title: "Formations · SmartCampus" };

export default function FormationsPage() {
  return (
    <CatalogueShell
      actif="formations"
      titre="Catalogue des formations"
      intro="Parcourez les formations, leurs programmes, prérequis et frais de scolarité."
    >
      <FormationsList />
    </CatalogueShell>
  );
}
