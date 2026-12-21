import type { Metadata } from "next";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { TarifsTable } from "@/src/components/catalogue/TarifsTable";

export const metadata: Metadata = { title: "Tarifs · SmartCampus" };

export default function TarifsPage() {
  return (
    <CatalogueShell
      actif="tarifs"
      titre="Frais de scolarité"
      intro="Tarifs officiels publiés et modalités de paiement, formation par formation."
    >
      <TarifsTable />
    </CatalogueShell>
  );
}
