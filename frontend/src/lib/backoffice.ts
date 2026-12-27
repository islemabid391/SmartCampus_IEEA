// frontend/src/lib/backoffice.ts
import { apiFetch } from "@/src/lib/api";

export interface FormationItem {
  id: number;
  code: string;
  titre: string;
  niveau?: string | null;
  duree_mois?: number | null;
  resume?: string | null;
  statut_publication?: string | null;
  etablissement_id?: number | null;
  etablissement_nom?: string | null;
  prerequis?: string[];
  conditions_admission?: string[];
  programmes?: { titre: string; matieres: string[] }[];
}

export interface TarifItem {
  id: number;
  formation_id: number;
  formation_titre?: string;
  libelle: string;
  montant: number;
  frais_scolarite?: number;
  devise: string;
  periodicite?: string | null;
  statut: string;
  date_debut?: string | null;
  date_fin?: string | null;
}

export interface ConditionAdmissionItem {
  id: number;
  formation_id: number;
  libelle: string;
  obligatoire: boolean;
  statut: string;
  date_debut?: string | null;
  date_fin?: string | null;
}

export interface CandidatSuiviItem {
  id: string;
  source: "rendez-vous" | "equivalence" | "entretien";
  candidat: string;
  formation: string;
  etat: string;
  date_reference?: string | null;
  notes?: string | null;
}

export interface TarifPayload {
  formation_id: number;
  libelle: string;
  montant: number;
  frais_scolarite?: number;
  devise: string;
  periodicite?: string | null;
  statut: string;
  date_debut?: string | null;
  date_fin?: string | null;
}

export interface CreneauItem {
  id: number;
  debut: string;
  fin: string;
  lieu_ou_lien?: string | null;
  reserve: boolean;
}

export interface CreneauPayload {
  debut: string;
  fin: string;
  lieu_ou_lien?: string | null;
}

function asArray<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === "object") {
    const obj = data as Record<string, unknown>;
    for (const key of [
      "items",
      "results",
      "data",
      "formations",
      "tarifs",
      "creneaux",
      "rendez_vous",
      "equivalences",
      "entretiens",
    ]) {
      if (Array.isArray(obj[key])) return obj[key] as T[];
    }
  }
  return [];
}

export async function listFormations(): Promise<FormationItem[]> {
  const raw = await apiFetch<unknown>("/formations");
  return asArray<Record<string, unknown>>(raw).map((f, idx) => {
    const etab = (f.etablissement as Record<string, unknown> | undefined) ?? {};
    return {
      id: Number(f.id ?? idx + 1),
      code: String(f.code ?? f.sigle ?? `FORM-${idx + 1}`),
      titre: String(f.titre ?? f.nom ?? f.intitule ?? "Formation"),
      niveau: (f.niveau as string | null | undefined) ?? null,
      duree_mois: typeof f.duree_mois === "number" ? f.duree_mois : null,
      resume: (f.resume as string | null | undefined) ?? (f.description as string | null | undefined) ?? null,
      statut_publication: String(f.statut_publication ?? f.statut ?? "publie"),
      etablissement_id: typeof f.etablissement_id === "number" ? f.etablissement_id : null,
      etablissement_nom: String(f.etablissement_nom ?? etab.nom ?? etab.sigle ?? ""),
      prerequis: Array.isArray(f.prerequis) ? f.prerequis.map(String) : [],
      conditions_admission: Array.isArray(f.conditions_admission) ? f.conditions_admission.map(String) : [],
      programmes: Array.isArray(f.programmes)
        ? (f.programmes as Record<string, unknown>[]).map((p) => ({
            titre: String(p.titre ?? p.nom ?? "Bloc"),
            matieres: Array.isArray(p.matieres) ? p.matieres.map(String) : [],
          }))
        : [],
    };
  });
}

export async function listTarifs(): Promise<TarifItem[]> {
  const raw = await apiFetch<unknown>("/tarifs");
  return asArray<Record<string, unknown>>(raw).map((t, idx) => ({
    id: Number(t.id ?? idx + 1),
    formation_id: Number(t.formation_id ?? 0),
    formation_titre: typeof t.formation_titre === "string" ? t.formation_titre : undefined,
    libelle: String(t.libelle ?? t.titre ?? "Frais de scolarité"),
    montant: Number(t.montant ?? 0),
    devise: String(t.devise ?? "TND"),
    periodicite: (t.periodicite as string | null | undefined) ?? null,
    statut: String(t.statut ?? "actif"),
    date_debut: (t.date_debut as string | null | undefined) ?? null,
    date_fin: (t.date_fin as string | null | undefined) ?? null,
  }));
}

export async function createTarif(payload: TarifPayload): Promise<TarifItem> {
  const body = {
    ...payload,
    frais_scolarite: payload.frais_scolarite ?? payload.montant,
  };
  const cleanPayload = Object.fromEntries(
    Object.entries(body).filter(([, v]) => v !== null && v !== undefined && v !== "")
  );
  const res = await apiFetch<Record<string, unknown>>("/tarifs", {
    method: "POST",
    body: JSON.stringify(cleanPayload),
  });
  return {
    id: Number(res.id ?? Date.now()),
    formation_id: Number(res.formation_id ?? payload.formation_id),
    libelle: String(res.libelle ?? payload.libelle),
    montant: Number(res.montant ?? res.frais_scolarite ?? payload.montant),
    frais_scolarite: Number(res.frais_scolarite ?? res.montant ?? payload.montant),
    devise: String(res.devise ?? payload.devise),
    periodicite: (res.periodicite as string | null | undefined) ?? payload.periodicite ?? null,
    statut: String(res.statut ?? payload.statut),
    date_debut: (res.date_debut as string | null | undefined) ?? payload.date_debut ?? null,
    date_fin: (res.date_fin as string | null | undefined) ?? payload.date_fin ?? null,
  };
}

export async function updateTarif(id: number, payload: Partial<TarifPayload>): Promise<TarifItem> {
  const res = await apiFetch<Record<string, unknown>>(`/tarifs/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  return {
    id: Number(res.id ?? id),
    formation_id: Number(res.formation_id ?? payload.formation_id ?? 0),
    libelle: String(res.libelle ?? payload.libelle ?? ""),
    montant: Number(res.montant ?? payload.montant ?? 0),
    devise: String(res.devise ?? payload.devise ?? "TND"),
    periodicite: (res.periodicite as string | null | undefined) ?? payload.periodicite ?? null,
    statut: String(res.statut ?? payload.statut ?? "actif"),
    date_debut: (res.date_debut as string | null | undefined) ?? payload.date_debut ?? null,
    date_fin: (res.date_fin as string | null | undefined) ?? payload.date_fin ?? null,
  };
}

export async function deleteTarif(id: number): Promise<void> {
  await apiFetch<void>(`/tarifs/${id}`, { method: "DELETE" });
}

export async function listConditionsAdmission(): Promise<ConditionAdmissionItem[]> {
  const raw = await apiFetch<unknown>("/conditions-admission");
  return asArray<Record<string, unknown>>(raw).map((c, idx) => ({
    id: Number(c.id ?? idx + 1),
    formation_id: Number(c.formation_id ?? 0),
    libelle: String(c.libelle ?? c.titre ?? "Condition"),
    obligatoire: Boolean(c.obligatoire ?? true),
    statut: String(c.statut ?? "actif"),
    date_debut: (c.date_debut as string | null | undefined) ?? null,
    date_fin: (c.date_fin as string | null | undefined) ?? null,
  }));
}

export async function listCandidatsSuivi(): Promise<CandidatSuiviItem[]> {
  const items: CandidatSuiviItem[] = [];

  const [rdvRes, eqRes, entRes] = await Promise.allSettled([
    apiFetch<unknown>("/responsable/rendez-vous"),
    apiFetch<unknown>("/responsable/equivalences"),
    apiFetch<unknown>("/responsable/entretiens"),
  ]);

  if (rdvRes.status === "fulfilled") {
    for (const r of asArray<Record<string, unknown>>(rdvRes.value)) {
      const idNum = r.id != null ? String(r.id) : "";
      items.push({
        id: idNum ? `rdv-${idNum}` : `rdv-row-${items.length + 1}`,
        source: "rendez-vous",
        candidat: String(
          r.candidat_nom ??
            r.candidat_email ??
            r.utilisateur_nom ??
            `Candidat #${r.utilisateur_id ?? ""}`
        ),
        formation: String(
          r.formation_nom ?? r.formation_titre ?? r.formation_code ?? "Rendez-vous d'orientation"
        ),
        etat: String(r.statut ?? r.etat ?? "propose"),
        date_reference: (r.date_heure ?? r.date_debut ?? r.created_at ?? null) as string | null,
        notes: (r.lieu_ou_lien ?? r.motif ?? r.notes ?? null) as string | null,
      });
    }
  }

  if (eqRes.status === "fulfilled") {
    for (const e of asArray<Record<string, unknown>>(eqRes.value)) {
      items.push({
        id: `eq-${String(e.id ?? e.demande_id ?? items.length + 1)}`,
        source: "equivalence",
        candidat: String(
          e.candidat_nom ?? e.candidat_email ?? `Dossier #${e.demande_id ?? e.id ?? ""}`
        ),
        formation: String(e.formation_visee ?? e.formation_titre ?? "Équivalence"),
        etat: String(e.statut ?? e.decision ?? "en_attente"),
        date_reference: (e.date_soumission ?? e.created_at ?? null) as string | null,
        notes: (e.commentaire ?? null) as string | null,
      });
    }
  }

  if (entRes.status === "fulfilled") {
    for (const s of asArray<Record<string, unknown>>(entRes.value)) {
      items.push({
        id: `ent-${String(s.id ?? s.session_id ?? items.length + 1)}`,
        source: "entretien",
        candidat: String(
          s.candidat_nom ?? s.candidat_email ?? `Session #${s.session_id ?? s.id ?? ""}`
        ),
        formation: String(s.formation_titre ?? "Entretien interactif"),
        etat: String(s.statut ?? "en_cours"),
        date_reference: (s.date_debut ?? s.created_at ?? null) as string | null,
        notes: null,
      });
    }
  }

  return items;
}

export async function confirmerRendezVous(id: number): Promise<void> {
  await apiFetch(`/responsable/rendez-vous/${id}/confirmer`, { method: "POST" });
}

export async function annulerRendezVous(id: number): Promise<void> {
  await apiFetch(`/responsable/rendez-vous/${id}/annuler`, { method: "POST" });
}

export async function listCreneauxResponsable(aVenir = true): Promise<CreneauItem[]> {
  const raw = await apiFetch<unknown>(`/responsable/creneaux?a_venir=${aVenir ? "true" : "false"}`);
  return asArray<Record<string, unknown>>(raw).map((c, idx) => ({
    id: Number(c.id ?? idx + 1),
    debut: String(c.debut ?? ""),
    fin: String(c.fin ?? ""),
    lieu_ou_lien: (c.lieu_ou_lien as string | null | undefined) ?? null,
    reserve: Boolean(c.reserve ?? false),
  }));
}

export async function createCreneauResponsable(payload: CreneauPayload): Promise<CreneauItem> {
  const body = {
    debut: payload.debut,
    fin: payload.fin,
    lieu_ou_lien: payload.lieu_ou_lien?.trim() ? payload.lieu_ou_lien.trim() : null,
  };
  const res = await apiFetch<Record<string, unknown>>("/responsable/creneaux", {
    method: "POST",
    body: JSON.stringify(body),
  });
  return {
    id: Number(res.id ?? Date.now()),
    debut: String(res.debut ?? body.debut),
    fin: String(res.fin ?? body.fin),
    lieu_ou_lien: (res.lieu_ou_lien as string | null | undefined) ?? body.lieu_ou_lien,
    reserve: Boolean(res.reserve ?? false),
  };
}

export async function deleteCreneauResponsable(id: number): Promise<void> {
  await apiFetch<void>(`/responsable/creneaux/${id}`, { method: "DELETE" });
}
