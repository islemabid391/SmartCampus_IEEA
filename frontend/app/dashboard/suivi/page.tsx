import type { Metadata } from "next";
import { DashboardShell } from "@/src/components/dashboard/DashboardShell";
import { ResponsableGuard } from "@/src/components/dashboard/ResponsableGuard";
import { SuiviTraitement } from "@/src/components/dashboard/SuiviTraitement";

export const metadata: Metadata = { title: "Suivi du traitement · SmartCampus" };

export default function SuiviPage() {
  return (
    <DashboardShell
      actif="suivi"
      titre="Suivi du traitement"
      intro="Suivez l'indexation de chaque document dans la base vectorielle, consultez les erreurs et relancez un traitement échoué."
    >
      <ResponsableGuard>
        <SuiviTraitement />
      </ResponsableGuard>
    </DashboardShell>
  );
}
