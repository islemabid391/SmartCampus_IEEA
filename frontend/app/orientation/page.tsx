import type { Metadata } from "next";
import { CatalogueShell } from "@/src/components/catalogue/CatalogueShell";
import { OrientationForm } from "@/src/components/orientation/OrientationForm";

export const metadata: Metadata = { title: "Orientation personnalisée · SmartCampus" };

export default function OrientationPage() {
  return (
    <CatalogueShell
      actif="orientation"
      titre="Orientation personnalisée"
      intro="Indiquez votre diplôme, votre niveau et vos objectifs : nous vous proposons les formations qui vous correspondent, avec les raisons du choix."
    >
      <OrientationForm />
    </CatalogueShell>
  );
}
