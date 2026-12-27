// frontend/src/lib/backoffice.ts
import { apiFetch } from "@/src/lib/api";
import { authFetch } from "@/src/lib/auth";
import { libelleCycle } from "@/src/lib/catalogue";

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
      niveau: (f.niveau as string | null | undefined) ?? (typeof f.cycle === "string" ? libelleCycle(f.cycle) : null),
      duree_mois:
        typeof f.duree_mois === "number" ? f.duree_mois : typeof f.duree_annees === "number" ? f.duree_annees * 12 : null,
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

/*
 * Tarifs : l'API attend frais_scolarite, devise (3 lettres), modalites_paiement,
 * statut_publication (brouillon / publie / archive) et valide_du / valide_au.
 * L'écran garde ses libellés (montant, libellé, périodicité, statut « actif ») : la conversion se fait ici.
 */
const STATUT_VERS_API: Record<string, string> = { actif: "publie", publie: "publie", brouillon: "brouillon", archive: "archive" };
const STATUT_DEPUIS_API: Record<string, string> = { publie: "actif", brouillon: "brouillon", archive: "archive" };
const SEPARATEUR = " · ";

function versTarifItem(t: Record<string, unknown>, idx = 0): TarifItem {
  const modalites = typeof t.modalites_paiement === "string" ? t.modalites_paiement : "";
  const [libelle, periodicite] = modalites.split(SEPARATEUR);
  const montant = Number(t.frais_scolarite ?? t.montant ?? 0);
  return {
    id: Number(t.id ?? idx + 1),
    formation_id: Number(t.formation_id ?? 0),
    formation_titre: typeof t.formation_titre === "string" ? t.formation_titre : undefined,
    libelle: libelle || "Frais de scolarité",
    montant,
    frais_scolarite: montant,
    devise: String(t.devise ?? "TND"),
    periodicite: periodicite ?? null,
    statut: STATUT_DEPUIS_API[String(t.statut_publication ?? "")] ?? String(t.statut ?? "brouillon"),
    date_debut: (t.valide_du ?? t.date_debut ?? null) as string | null,
    date_fin: (t.valide_au ?? t.date_fin ?? null) as string | null,
  };
}

function versCorpsTarif(p: Partial<TarifPayload>): Record<string, unknown> {
  const corps: Record<string, unknown> = {};
  if (p.formation_id !== undefined) corps.formation_id = p.formation_id;
  if (p.montant !== undefined) corps.frais_scolarite = p.frais_scolarite ?? p.montant;
  if (p.devise !== undefined) corps.devise = p.devise.trim().toUpperCase().slice(0, 3);
  if (p.libelle !== undefined) {
    corps.modalites_paiement = p.periodicite ? `${p.libelle}${SEPARATEUR}${p.periodicite}` : p.libelle;
  }
  if (p.statut !== undefined) corps.statut_publication = STATUT_VERS_API[p.statut] ?? "brouillon";
  if (p.date_debut !== undefined) corps.valide_du = p.date_debut || null;
  if (p.date_fin !== undefined) corps.valide_au = p.date_fin || null;
  return corps;
}

/** Tous les tarifs (brouillons compris) : route réservée aux responsables. */
export async function listTarifs(): Promise<TarifItem[]> {
  const raw = await authFetch<unknown>("/tarifs");
  return asArray<Record<string, unknown>>(raw).map(versTarifItem);
}

export async function createTarif(payload: TarifPayload): Promise<TarifItem> {
  const res = await authFetch<Record<string, unknown>>("/tarifs", {
    method: "POST",
    body: JSON.stringify(versCorpsTarif(payload)),
  });
  return versTarifItem(res);
}

export async function updateTarif(id: number, payload: Partial<TarifPayload>): Promise<TarifItem> {
  const res = await authFetch<Record<string, unknown>>(`/tarifs/${id}`, {
    method: "PATCH",
    body: JSON.stringify(versCorpsTarif(payload)),
  });
  return versTarifItem(res);
}

export async function deleteTarif(id: number): Promise<void> {
  await authFetch<void>(`/tarifs/${id}`, { method: "DELETE" });
}

const TYPES_CONDITION: Record<string, string> = {
  diplome: "Diplôme",
  moyenne: "Moyenne",
  concours: "Concours",
  dossier: "Étude de dossier",
};

/** Conditions d'admission (toutes, brouillons compris) : route réservée aux responsables. */
export async function listConditionsAdmission(): Promise<ConditionAdmissionItem[]> {
  const raw = await authFetch<unknown>("/conditions-admission");
  return asArray<Record<string, unknown>>(raw).map((c, idx) => {
    const type = TYPES_CONDITION[String(c.type ?? "")] ?? "Condition";
    const precision = [
      c.niveau_requis ? String(c.niveau_requis) : "",
      c.valeur_min !== null && c.valeur_min !== undefined ? `minimum ${Number(c.valeur_min)}` : "",
    ]
      .filter(Boolean)
      .join(", ");
    return {
      id: Number(c.id ?? idx + 1),
      formation_id: Number(c.formation_id ?? 0),
      libelle: String(c.libelle ?? c.description ?? (precision ? `${type} : ${precision}` : type)),
      obligatoire: Boolean(c.obligatoire ?? true),
      statut: STATUT_DEPUIS_API[String(c.statut_publication ?? "")] ?? String(c.statut ?? "brouillon"),
      date_debut: (c.valide_du ?? c.date_debut ?? null) as string | null,
      date_fin: (c.valide_au ?? c.date_fin ?? null) as string | null,
    };
  });
}

/**
 * Suivi des candidats : rendez-vous (SA-75), rapports d'équivalence (SA-72) et entretiens (SA-78).
 * Une source indisponible n'empêche pas d'afficher les autres ; si les trois échouent, l'erreur remonte.
 */
export async function listCandidatsSuivi(): Promise<CandidatSuiviItem[]> {
  const items: CandidatSuiviItem[] = [];

  const resultats = await Promise.allSettled([
    authFetch<unknown>("/responsable/rendez-vous"),
    authFetch<unknown>("/responsable/equivalences"),
    authFetch<unknown>("/responsable/entretiens"),
  ]);
  const [rdvRes, eqRes, entRes] = resultats;
  if (resultats.every((r) => r.status === "rejected")) throw (rdvRes as PromiseRejectedResult).reason;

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
          r.formation_nom ?? r.formation_titre ?? r.formation_code ?? "Rendez-vous d'admission"
        ),
        etat: String(r.statut ?? r.etat ?? "propose"),
        date_reference: (r.date_heure ?? r.date_debut ?? r.created_at ?? null) as string | null,
        notes: (r.lieu_ou_lien ?? r.motif ?? r.notes ?? null) as string | null,
      });
    }
  }

  if (eqRes.status === "fulfilled") {
    for (const e of asArray<Record<string, unknown>>(eqRes.value)) {
      const taux = e.taux_indicatif !== undefined && e.taux_indicatif !== null ? Number(e.taux_indicatif) : null;
      const note =
        taux !== null
          ? `Taux indicatif : ${taux} %`
          : ((e.commentaire as string | null | undefined) ?? null);
      items.push({
        id: `eq-${String(e.id ?? e.demande_id ?? items.length + 1)}`,
        source: "equivalence",
        candidat: String(e.candidat_nom ?? e.candidat_email ?? `Demande #${e.demande_id ?? e.id ?? ""}`),
        formation: String(
          e.formation_nom ??
            e.formation_visee ??
            e.formation_titre ??
            `Formation #${e.formation_cible_id ?? ""}`
        ),
        etat: String(e.statut ?? e.decision ?? "en_attente"),
        date_reference: (e.date_generation ?? e.date_soumission ?? e.created_at ?? null) as string | null,
        notes: note,
      });
    }
  }

  if (entRes.status === "fulfilled") {
    for (const s of asArray<Record<string, unknown>>(entRes.value)) {
      items.push({
        id: `ent-${String(s.id ?? s.session_id ?? items.length + 1)}`,
        source: "entretien",
        candidat: String(s.candidat_nom ?? s.candidat_email ?? `Session #${s.session_id ?? s.id ?? ""}`),
        formation: String(s.formation ?? s.formation_nom ?? s.formation_titre ?? "Entretien interactif"),
        etat: String(s.statut ?? "en_cours"),
        date_reference: (s.date_debut ?? s.created_at ?? null) as string | null,
        notes: typeof s.progression === "number" ? `Progression : ${s.progression} %` : null,
      });
    }
  }

  return items;
}

export async function confirmerRendezVous(id: number): Promise<void> {
  await authFetch(`/responsable/rendez-vous/${id}/confirmer`, { method: "POST" });
}

export async function annulerRendezVous(id: number): Promise<void> {
  await authFetch(`/responsable/rendez-vous/${id}/annuler`, { method: "POST" });
}

export async function listCreneauxResponsable(aVenir = true): Promise<CreneauItem[]> {
  const raw = await authFetch<unknown>(`/responsable/creneaux?a_venir=${aVenir ? "true" : "false"}`);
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
  const res = await authFetch<Record<string, unknown>>("/responsable/creneaux", {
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
  await authFetch<void>(`/responsable/creneaux/${id}`, { method: "DELETE" });
}
