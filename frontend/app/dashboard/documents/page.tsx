import type { Metadata } from "next";
import { DashboardShell } from "@/src/components/dashboard/DashboardShell";
import { DocumentsManager } from "@/src/components/dashboard/DocumentsManager";
import { ResponsableGuard } from "@/src/components/dashboard/ResponsableGuard";

export const metadata: Metadata = { title: "Documents officiels · SmartCampus" };

export default function DocumentsPage() {
  return (
    <DashboardShell
      actif="documents"
      titre="Documents officiels"
      intro="Importez, mettez à jour, publiez ou retirez les documents sur lesquels l'assistant s'appuie pour répondre."
    >
      <ResponsableGuard>
        <DocumentsManager />
      </ResponsableGuard>
    </DashboardShell>
  );
}
