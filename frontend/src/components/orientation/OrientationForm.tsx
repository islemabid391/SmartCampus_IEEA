"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { libelleCycle, libelleDuree, messageErreur } from "@/src/lib/catalogue";
import {
  demanderOrientation,
  LIBELLE_COMPATIBILITE,
  listeInterets,
  NIVEAUX,
  OBJECTIFS,
  SECTIONS,
  type ProfilOrientation,
  type ResultatOrientation,
} from "@/src/lib/orientation";

type Etat =
  | { statut: "saisie" }
  | { statut: "envoi" }
  | { statut: "erreur"; message: string }
  | { statut: "resultat"; resultat: ResultatOrientation };

export function OrientationForm() {
  const [niveau, setNiveau] = useState("");
  const [section, setSection] = useState("");
  const [interets, setInterets] = useState("");
  const [objectif, setObjectif] = useState("");
  const [moyenne, setMoyenne] = useState("");
  const [etat, setEtat] = useState<Etat>({ statut: "saisie" });

  const manquants =
    etat.statut === "resultat" ? new Set(etat.resultat.informations_manquantes.map((i) => i.champ)) : new Set<string>();

  async function envoyer(e: FormEvent) {
    e.preventDefault();
    const profil: ProfilOrientation = {};
    if (niveau) profil.niveau_scolaire = niveau;
    if (section) profil.section_bac = section;
    const liste = listeInterets(interets);
    if (liste.length) profil.centres_interet = liste;
    if (objectif.trim()) profil.objectif_professionnel = objectif.trim();
    if (moyenne.trim() !== "") profil.moyenne = Number(moyenne.replace(",", "."));
    if (profil.moyenne !== undefined && !(profil.moyenne >= 0 && profil.moyenne <= 20)) {
      setEtat({ statut: "erreur", message: "La moyenne doit être comprise entre 0 et 20." });
      return;
    }
    setEtat({ statut: "envoi" });
    try {
      setEtat({ statut: "resultat", resultat: await demanderOrientation(profil) });
    } catch (err) {
      setEtat({ statut: "erreur", message: messageErreur(err) });
    }
  }

  const aRenseigner = (champ: string) =>
    manquants.has(champ) ? (
      <small className="sc-cat-missing" role="alert">
        À renseigner
      </small>
    ) : null;

  return (
    <>
      <form className="sc-cat-form" onSubmit={envoyer} noValidate>
        <label className="sc-field">
          <span>Niveau d&apos;études actuel</span>
          <select value={niveau} onChange={(e) => setNiveau(e.target.value)} aria-invalid={manquants.has("niveau_scolaire")}>
            <option value="">Choisir…</option>
            {NIVEAUX.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          {aRenseigner("niveau_scolaire")}
        </label>

        <label className="sc-field">
          <span>Diplôme : section du baccalauréat</span>
          <select value={section} onChange={(e) => setSection(e.target.value)} aria-invalid={manquants.has("section_bac")}>
            <option value="">Choisir…</option>
            {SECTIONS.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          {aRenseigner("section_bac")}
        </label>

        <label className="sc-field">
          <span>Domaine qui vous intéresse</span>
          <input
            value={interets}
            maxLength={200}
            onChange={(e) => setInterets(e.target.value)}
            placeholder="Informatique, gestion… (séparés par des virgules)"
            aria-invalid={manquants.has("centres_interet")}
          />
          {aRenseigner("centres_interet")}
        </label>

        <label className="sc-field">
          <span>Objectif</span>
          <input
            list="objectifs"
            value={objectif}
            maxLength={300}
            onChange={(e) => setObjectif(e.target.value)}
            placeholder="Licence, cycle ingénieur, mastère ou métier visé"
            aria-invalid={manquants.has("objectif_professionnel")}
          />
          <datalist id="objectifs">
            {OBJECTIFS.map((o) => (
              <option key={o} value={o} />
            ))}
          </datalist>
          {aRenseigner("objectif_professionnel")}
        </label>

        <label className="sc-field">
          <span>Moyenne au baccalauréat (facultatif)</span>
          <input
            inputMode="decimal"
            value={moyenne}
            onChange={(e) => setMoyenne(e.target.value)}
            placeholder="Ex. 14,5"
          />
          <small>Elle sert à vérifier les moyennes minimales exigées.</small>
        </label>

        <div className="sc-actions">
          <button type="submit" className="sc-btn sc-btn-primary" disabled={etat.statut === "envoi"}>
            {etat.statut === "envoi" ? "Analyse en cours…" : "Voir les formations recommandées"}
          </button>
        </div>
      </form>

      {etat.statut === "erreur" && (
        <div className="sc-banner sc-banner-error" role="alert">
          <p>{etat.message}</p>
        </div>
      )}
      {etat.statut === "resultat" && <Resultat resultat={etat.resultat} />}
    </>
  );
}

function Resultat({ resultat }: { resultat: ResultatOrientation }) {
  if (!resultat.complet) {
    return (
      <section className="sc-cat-result" aria-labelledby="res-titre" role="status">
        <h2 id="res-titre">Il nous manque quelques informations</h2>
        <ul className="sc-cat-list">
          {resultat.informations_manquantes.map((i) => (
            <li key={i.champ}>{i.question}</li>
          ))}
        </ul>
      </section>
    );
  }

  return (
    <section className="sc-cat-result" aria-labelledby="res-titre" role="status">
      <h2 id="res-titre">
        {resultat.recommandations.length > 0 ? "Formations recommandées" : "Aucune formation recommandée"}
      </h2>

      {resultat.recommandations.length === 0 && (
        <p className="sc-cat-muted">
          Aucune formation publiée ne correspond à ce profil. Essayez un autre domaine ou posez la question à
          l&apos;assistant.
        </p>
      )}

      <ul className="sc-cat-grid">
        {resultat.recommandations.map((r) => (
          <li key={r.formation_id} className="sc-cat-card">
            <p className="sc-cat-kicker">
              {r.etablissement.code} · {libelleCycle(r.cycle)}
            </p>
            <h3 className="sc-cat-card-title">
              <Link href={`/formations/${r.formation_id}`}>{r.nom}</Link>
            </h3>
            <p className="sc-cat-meta">{libelleDuree(r.duree_annees)}</p>
            <p className="sc-cat-badge" data-niveau={r.compatibilite}>
              {LIBELLE_COMPATIBILITE[r.compatibilite] ?? r.compatibilite} ({r.score}/100)
            </p>
            {r.raisons.length > 0 && (
              <>
                <p className="sc-cat-sub">Pourquoi cette formation</p>
                <ul className="sc-cat-list">
                  {r.raisons.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              </>
            )}
            {r.prerequis.length > 0 && (
              <>
                <p className="sc-cat-sub">Admission</p>
                <ul className="sc-cat-list">
                  {r.prerequis.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              </>
            )}
            {r.a_verifier.length > 0 && (
              <>
                <p className="sc-cat-sub">À vérifier</p>
                <ul className="sc-cat-list">
                  {r.a_verifier.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
              </>
            )}
            <Link className="sc-btn sc-btn-line" href={`/formations/${r.formation_id}`} aria-label={`Voir la fiche : ${r.nom}`}>
              Voir la fiche
            </Link>
          </li>
        ))}
      </ul>

      {resultat.ecartees.length > 0 && (
        <details className="sc-details">
          <summary>Formations du domaine non adaptées à votre profil ({resultat.ecartees.length})</summary>
          <ul className="sc-cat-list">
            {resultat.ecartees.map((e) => (
              <li key={e.formation_id}>
                <strong>{e.nom}</strong> ({e.etablissement}) : {e.raison}
              </li>
            ))}
          </ul>
        </details>
      )}

      <p className="sc-cat-muted">{resultat.avertissement}</p>
      <div className="sc-actions">
        <Link className="sc-btn sc-btn-line" href="/">
          Poser une question à l&apos;assistant
        </Link>
      </div>
    </section>
  );
}
