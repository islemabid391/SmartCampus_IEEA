"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  formaterDate,
  formaterMontant,
  libelleCondition,
  libelleCycle,
  libelleDuree,
  lireFormation,
  messageErreur,
  TYPES_CONDITION,
  type FormationDetail,
} from "@/src/lib/catalogue";
import { Chargement, Erreur } from "./Etats";

type Etat =
  | { statut: "chargement" }
  | { statut: "introuvable" }
  | { statut: "erreur"; message: string }
  | { statut: "pret"; f: FormationDetail };

export function FormationFiche({ id }: { id: string }) {
  const [etat, setEtat] = useState<Etat>({ statut: "chargement" });
  const [essai, setEssai] = useState(0);

  useEffect(() => {
    let annule = false;
    lireFormation(id)
      .then((f) => !annule && setEtat({ statut: "pret", f }))
      .catch((e) => {
        if (annule) return;
        setEtat(
          (e as { status?: number })?.status === 404
            ? { statut: "introuvable" }
            : { statut: "erreur", message: messageErreur(e) }
        );
      });
    return () => {
      annule = true;
    };
  }, [id, essai]);

  const recharger = useCallback(() => {
    setEtat({ statut: "chargement" });
    setEssai((n) => n + 1);
  }, []);

  if (etat.statut === "chargement") return <Chargement texte="Chargement de la formation…" />;
  if (etat.statut === "erreur") return <Erreur message={etat.message} onRetry={recharger} />;
  if (etat.statut === "introuvable") {
    return (
      <p className="sc-cat-state">
        Cette formation n&apos;existe pas ou n&apos;est plus publiée. <Link href="/formations">Retour au catalogue</Link>
      </p>
    );
  }

  const { f } = etat;
  return (
    <article className="sc-cat-fiche">
      <p className="sc-cat-kicker">
        {f.etablissement.nom} ({f.etablissement.code}) · {libelleCycle(f.cycle)}
      </p>
      <h2 className="sc-cat-fiche-title">{f.nom}</h2>
      <p className="sc-cat-meta">
        {libelleDuree(f.duree_annees)}
        {f.langue ? ` · ${f.langue}` : ""}
        {f.modalites ? ` · ${f.modalites}` : ""}
      </p>
      {f.description && <p className="sc-cat-text">{f.description}</p>}

      <section aria-labelledby="sec-programme">
        <h3 id="sec-programme">Programme et spécialités</h3>
        {f.programme.length === 0 ? (
          <p className="sc-cat-muted">Programme détaillé non publié.</p>
        ) : (
          <ul className="sc-cat-list">
            {f.programme.map((s) => (
              <li key={s.nom}>
                <strong>{s.nom}</strong>
                {s.description ? ` : ${s.description}` : ""}
              </li>
            ))}
          </ul>
        )}
        {f.debouches && (
          <p className="sc-cat-text">
            <strong>Débouchés :</strong> {f.debouches}
          </p>
        )}
      </section>

      <section aria-labelledby="sec-prerequis">
        <h3 id="sec-prerequis">Prérequis d&apos;admission</h3>
        {f.prerequis.length === 0 ? (
          <p className="sc-cat-muted">Aucune condition publiée pour le moment.</p>
        ) : (
          <ul className="sc-cat-list">
            {f.prerequis.map((c, i) => (
              <li key={i}>
                <strong>{TYPES_CONDITION[c.type] ?? c.type}</strong> : {libelleCondition(c)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="sec-frais">
        <h3 id="sec-frais">Frais de scolarité et paiement</h3>
        {f.tarifs.length === 0 ? (
          <p className="sc-cat-muted">Tarif non publié : contactez l&apos;établissement.</p>
        ) : (
          <ul className="sc-cat-list">
            {f.tarifs.map((t, i) => {
              const fin = formaterDate(t.valide_au);
              return (
                <li key={i}>
                  <strong>{formaterMontant(t.frais_scolarite, t.devise)}</strong>
                  {t.modalites_paiement ? ` · Paiement : ${t.modalites_paiement}` : ""}
                  {fin ? ` · valable jusqu'au ${fin}` : ""}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {f.passerelles.length > 0 && (
        <section aria-labelledby="sec-passerelles">
          <h3 id="sec-passerelles">Passerelles</h3>
          <ul className="sc-cat-list">
            {f.passerelles.map((p) => (
              <li key={p.formation_cible}>
                <strong>{p.formation_cible}</strong>
                {p.conditions ? ` : ${p.conditions}` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="sc-actions">
        <Link className="sc-btn sc-btn-primary" href="/">
          Poser une question à l&apos;assistant
        </Link>
        <Link className="sc-btn sc-btn-line" href={`/preinscription?formation=${f.id}`}>
          Se préinscrire
        </Link>
        <Link className="sc-btn sc-btn-line" href="/formations">
          Retour au catalogue
        </Link>
      </div>
      {f.source_url && (
        <p className="sc-cat-muted">
          Source officielle :{" "}
          <a href={f.source_url} target="_blank" rel="noreferrer">
            {f.source_url}
          </a>
        </p>
      )}
    </article>
  );
}
