"use client";

import { useEffect, useState } from "react";
import { ApiError, checkBackendHealth } from "@/src/lib/api";
import { getAccessToken, getMe, type UtilisateurProfil } from "@/src/lib/auth";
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
import {
  BackofficeShell,
  type BackofficeTab,
} from "@/src/components/backoffice/BackofficeShell";
import { FormationsManager } from "@/src/components/backoffice/FormationsManager";
import { TarifsManager } from "@/src/components/backoffice/TarifsManager";
import { CandidatsTracker } from "@/src/components/backoffice/CandidatsTracker";
import { CreneauxManager } from "@/src/components/backoffice/CreneauxManager";
import { DocumentsRagManager } from "@/src/components/backoffice/DocumentsRagManager";

export default function BackofficePage() {
  const [tab, setTab] = useState<BackofficeTab>("formations");
  const [online, setOnline] = useState<boolean | null>(null);
  const [user, setUser] = useState<UtilisateurProfil | null>(null);
  const [formations, setFormations] = useState<FormationItem[]>([]);
  const [conditions, setConditions] = useState<ConditionAdmissionItem[]>([]);
  const [tarifs, setTarifs] = useState<TarifItem[]>([]);
  const [candidats, setCandidats] = useState<CandidatSuiviItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    if (!getAccessToken()) {
      window.location.replace("/");
      return () => {
        active = false;
      };
    }

    (async () => {
      setLoading(true);
      setError(null);
      try {
        const health = await checkBackendHealth().catch(() => null);
        if (active) setOnline(Boolean(health));

        const me = await getMe();
        if (!active) return;

        const role = me.role?.toLowerCase().trim();
        if (role !== "responsable") {
          window.location.replace("/");
          return;
        }

        setUser(me);

        const [fData, condData, tData, cData] = await Promise.all([
          listFormations().catch(() => []),
          listConditionsAdmission().catch(() => []),
          listTarifs().catch(() => []),
          listCandidatsSuivi().catch(() => []),
        ]);
        if (!active) return;
        setFormations(fData);
        setConditions(condData);
        setTarifs(tData);
        setCandidats(cData);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          window.location.replace("/");
          return;
        }
        setError(err instanceof Error ? err.message : "Chargement impossible.");
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, []);

  function handleTarifSaved(item: TarifItem, isEdit: boolean) {
    setTarifs((prev) =>
      isEdit ? prev.map((t) => (t.id === item.id ? item : t)) : [item, ...prev]
    );
  }

  function handleTarifDeleted(id: number) {
    setTarifs((prev) => prev.filter((t) => t.id !== id));
  }

  if (loading || !user) {
    return (
      <div className="sc-shell">
        <div className="sc-card">
          {error ? (
            <p className="sc-form-error" role="alert">
              {error}
            </p>
          ) : (
            "Vérification des accès…"
          )}
        </div>
      </div>
    );
  }

  const candidatsKey = candidats.map((c) => c.id).join("|");

  return (
    <BackofficeShell
      activeTab={tab}
      onTabChange={setTab}
      online={online}
      userLabel={`${user.prenom} ${user.nom}`}
    >
      {error ? (
        <div className="sc-card" role="alert">
          <p className="sc-form-error">{error}</p>
        </div>
      ) : tab === "formations" ? (
        <FormationsManager formations={formations} conditions={conditions} />
      ) : tab === "tarifs" ? (
        <TarifsManager
          tarifs={tarifs}
          formations={formations}
          onSaved={handleTarifSaved}
          onDeleted={handleTarifDeleted}
        />
      ) : tab === "candidats" ? (
        <CandidatsTracker key={candidatsKey} candidats={candidats} />
      ) : tab === "creneaux" ? (
        <CreneauxManager />
      ) : (
        <DocumentsRagManager />
      )}
    </BackofficeShell>
  );
}
