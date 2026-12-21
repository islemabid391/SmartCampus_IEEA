"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { CYCLES, formaterMontant, libelleCycle, libelleDuree, type FormationResume } from "@/src/lib/catalogue";
import { Chargement, Erreur } from "./Etats";
import { useCatalogue } from "./useCatalogue";

function normaliser(t: string): string {
  return t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function Carte({ f }: { f: FormationResume }) {
  return (
    <li className="sc-cat-card">
      <p className="sc-cat-kicker">
        {f.etablissement.code} · {libelleCycle(f.cycle)}
      </p>
      <h2 className="sc-cat-card-title">
        <Link href={`/formations/${f.id}`}>{f.nom}</Link>
      </h2>
      <p className="sc-cat-meta">
        {libelleDuree(f.duree_annees)}
        {f.langue ? ` · ${f.langue}` : ""}
        {f.modalites ? ` · ${f.modalites}` : ""}
      </p>
      {f.specialites.length > 0 && <p className="sc-cat-spec">Spécialités : {f.specialites.join(", ")}</p>}
      <p className="sc-cat-price">
        {f.tarif ? `Frais : ${formaterMontant(f.tarif.frais_scolarite, f.tarif.devise)}` : "Frais : nous consulter"}
      </p>
      <Link className="sc-btn sc-btn-line" href={`/formations/${f.id}`} aria-label={`Voir la fiche : ${f.nom}`}>
        Voir la fiche
      </Link>
    </li>
  );
}

export function FormationsList() {
  const { etat, recharger } = useCatalogue();
  const [texte, setTexte] = useState("");
  const [cycle, setCycle] = useState("");
  const [ecole, setEcole] = useState("");

  const formations = useMemo(() => (etat.statut === "pret" ? etat.formations : []), [etat]);
  const ecoles = useMemo(
    () => Array.from(new Set(formations.map((f) => f.etablissement.code))).sort(),
    [formations]
  );
  const visibles = useMemo(() => {
    const mot = normaliser(texte.trim());
    return formations.filter(
      (f) =>
        (!cycle || f.cycle === cycle) &&
        (!ecole || f.etablissement.code === ecole) &&
        (!mot || normaliser(`${f.nom} ${f.code} ${f.specialites.join(" ")}`).includes(mot))
    );
  }, [formations, texte, cycle, ecole]);

  if (etat.statut === "chargement") return <Chargement texte="Chargement des formations…" />;
  if (etat.statut === "erreur") return <Erreur message={etat.message} onRetry={recharger} />;

  return (
    <>
      <form className="sc-cat-filters" role="search" onSubmit={(e) => e.preventDefault()}>
        <label className="sc-field">
          <span>Rechercher</span>
          <input type="search" value={texte} onChange={(e) => setTexte(e.target.value)} placeholder="Informatique, gestion…" />
        </label>
        <label className="sc-field">
          <span>Établissement</span>
          <select value={ecole} onChange={(e) => setEcole(e.target.value)}>
            <option value="">Tous</option>
            {ecoles.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="sc-field">
          <span>Niveau</span>
          <select value={cycle} onChange={(e) => setCycle(e.target.value)}>
            <option value="">Tous</option>
            {Object.entries(CYCLES).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </form>

      <p className="sc-cat-count" role="status">
        {visibles.length} formation{visibles.length > 1 ? "s" : ""}
      </p>
      {visibles.length === 0 ? (
        <p className="sc-cat-state">Aucune formation ne correspond à votre recherche.</p>
      ) : (
        <ul className="sc-cat-grid">
          {visibles.map((f) => (
            <Carte key={f.id} f={f} />
          ))}
        </ul>
      )}
    </>
  );
}
