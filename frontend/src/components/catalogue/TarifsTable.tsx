"use client";

import Link from "next/link";
import { formaterMontant, libelleCycle } from "@/src/lib/catalogue";
import { Chargement, Erreur } from "./Etats";
import { useCatalogue } from "./useCatalogue";

export function TarifsTable() {
  const { etat, recharger } = useCatalogue();
  if (etat.statut === "chargement") return <Chargement texte="Chargement des tarifs…" />;
  if (etat.statut === "erreur") return <Erreur message={etat.message} onRetry={recharger} />;

  const lignes = [...etat.formations].sort(
    (a, b) => a.etablissement.code.localeCompare(b.etablissement.code) || a.nom.localeCompare(b.nom)
  );
  if (lignes.length === 0) return <p className="sc-cat-state">Aucun tarif publié pour le moment.</p>;

  return (
    <div className="sc-cat-tablewrap">
      <table className="sc-cat-table">
        <caption className="sc-sr-only">Frais de scolarité par formation</caption>
        <thead>
          <tr>
            <th scope="col">Établissement</th>
            <th scope="col">Formation</th>
            <th scope="col">Niveau</th>
            <th scope="col">Frais de scolarité</th>
            <th scope="col">Modalités de paiement</th>
          </tr>
        </thead>
        <tbody>
          {lignes.map((f) => (
            <tr key={f.id}>
              <td>{f.etablissement.code}</td>
              <th scope="row">
                <Link href={`/formations/${f.id}`}>{f.nom}</Link>
              </th>
              <td>{libelleCycle(f.cycle)}</td>
              <td>{f.tarif ? formaterMontant(f.tarif.frais_scolarite, f.tarif.devise) : "Nous consulter"}</td>
              <td>{f.tarif?.modalites_paiement ?? "Non précisées"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
