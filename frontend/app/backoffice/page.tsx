"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";
import { ResponsableGuard } from "@/src/components/dashboard/ResponsableGuard";
import { checkBackendHealth } from "@/src/lib/api";
import type { UtilisateurProfil } from "@/src/lib/auth";
import {
  listCandidatsSuivi,
  listConditionsAdmission,
  listFormations,
  listTarifs,
  type CandidatSuiviItem,
  type ConditionAdmissionItem,
  type FormationItem,
  type TarifItem,
} from "@/src/lib/backoffice";
import { messageErreur } from "@/src/lib/erreurs";
import { BackofficeShell, type BackofficeTab } from "@/src/components/backoffice/BackofficeShell";
import { FormationsManager } from "@/src/components/backoffice/FormationsManager";
import { TarifsManager } from "@/src/components/backoffice/TarifsManager";
import { CandidatsTracker } from "@/src/components/backoffice/CandidatsTracker";
import { CreneauxManager } from "@/src/components/backoffice/CreneauxManager";
import { DocumentsManager } from "@/src/components/dashboard/DocumentsManager";
import { SuiviTraitement } from "@/src/components/dashboard/SuiviTraitement";

/** Accès : même contrôle que l'espace responsable (connexion, puis rôle), avec un message clair. */
export default function BackofficePage() {
  const { user, ready } = useAuth();

  if (!ready || !user || user.role !== "responsable") {
    return (
      <main className="sc-standalone">
        <ResponsableGuard>{null}</ResponsableGuard>
      </main>
    );
  }
  return <Backoffice user={user} />;
}

type Donnees = {
  formations: FormationItem[];
  conditions: ConditionAdmissionItem[];
  tarifs: TarifItem[];
  candidats: CandidatSuiviItem[];
  /** Sources qui n'ont pas pu être chargées, avec la raison (au lieu d'une liste vide silencieuse). */
  echecs: string[];
};

const SOURCES = ["Formations", "Conditions d'admission", "Tarifs", "Suivi des candidats"] as const;

function Backoffice({ user }: { user: UtilisateurProfil }) {
  const { authVersion } = useAuth();
  const [tab, setTab] = useState<BackofficeTab>("formations");
  const [online, setOnline] = useState<boolean | null>(null);
  const [donnees, setDonnees] = useState<Donnees | null>(null);

  useEffect(() => {
    let active = true;
    checkBackendHealth()
      .then(() => active && setOnline(true))
      .catch(() => active && setOnline(false));

    Promise.allSettled([listFormations(), listConditionsAdmission(), listTarifs(), listCandidatsSuivi()]).then(
      ([f, c, t, s]) => {
        if (!active) return;
        const echecs = [f, c, t, s].flatMap((r, i) =>
          r.status === "rejected" ? [`${SOURCES[i]} : ${messageErreur(r.reason)}`] : []
        );
        setDonnees({
          formations: f.status === "fulfilled" ? f.value : [],
          conditions: c.status === "fulfilled" ? c.value : [],
          tarifs: t.status === "fulfilled" ? t.value : [],
          candidats: s.status === "fulfilled" ? s.value : [],
          echecs,
        });
      }
    );
    return () => {
      active = false;
    };
  }, [authVersion]);

  function handleTarifSaved(item: TarifItem, isEdit: boolean) {
    setDonnees((d) =>
      d && { ...d, tarifs: isEdit ? d.tarifs.map((t) => (t.id === item.id ? item : t)) : [item, ...d.tarifs] }
    );
  }

  function handleTarifDeleted(id: number) {
    setDonnees((d) => d && { ...d, tarifs: d.tarifs.filter((t) => t.id !== id) });
  }

  const candidatsKey = donnees ? donnees.candidats.map((c) => c.id).join("|") : "";

  return (
    <BackofficeShell activeTab={tab} onTabChange={setTab} online={online} userLabel={`${user.prenom} ${user.nom}`}>
      {!donnees ? (
        <p className="bo-muted" role="status">
          Chargement des données…
        </p>
      ) : (
        <>
          {donnees.echecs.length > 0 && (
            <div className="bo-error" role="alert">
              <p>Certaines données n&apos;ont pas pu être chargées :</p>
              <ul>
                {donnees.echecs.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </div>
          )}
          {tab === "formations" ? (
            <FormationsManager formations={donnees.formations} conditions={donnees.conditions} />
          ) : tab === "tarifs" ? (
            <TarifsManager
              tarifs={donnees.tarifs}
              formations={donnees.formations}
              onSaved={handleTarifSaved}
              onDeleted={handleTarifDeleted}
            />
          ) : tab === "candidats" ? (
            <CandidatsTracker
              key={candidatsKey}
              candidats={donnees.candidats}
              formations={donnees.formations}
            />
          ) : tab === "creneaux" ? (
            <CreneauxManager />
          ) : tab === "documents" ? (
            <DocumentsManager />
          ) : (
            <SuiviTraitement />
          )}
        </>
      )}
    </BackofficeShell>
  );
}
