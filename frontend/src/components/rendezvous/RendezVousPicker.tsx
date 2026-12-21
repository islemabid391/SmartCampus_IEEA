"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";
import { Chargement, Erreur } from "@/src/components/catalogue/Etats";
import { ApiError } from "@/src/lib/api";
import { getAccessToken } from "@/src/lib/auth";
import { messageErreur } from "@/src/lib/catalogue";
import { libelleStatut, listerPreinscriptions, peutPrendreRendezVous, type Preinscription } from "@/src/lib/preinscription";
import {
  estActif,
  formaterJour,
  formaterPlage,
  grouperParJour,
  libelleStatutRdv,
  listerCreneaux,
  listerMesRendezVous,
  reserverCreneau,
  type Creneau,
  type RendezVous,
} from "@/src/lib/rendezvous";

type Donnees =
  | { cle: string; statut: "erreur"; message: string }
  | { cle: string; statut: "pret"; preinscriptions: Preinscription[]; rendezVous: RendezVous[] };

type Creneaux =
  | { cle: string; statut: "erreur"; message: string }
  | { cle: string; statut: "pret"; liste: Creneau[] };

type Reservation =
  | { statut: "choix" }
  | { statut: "envoi" }
  | { statut: "erreur"; message: string }
  | { statut: "confirme"; rendezVous: RendezVous };

export function RendezVousPicker({ preinscriptionInitiale }: { preinscriptionInitiale?: string }) {
  const { ready, user, authVersion, requireAuth } = useAuth();
  const [essai, setEssai] = useState(0);
  const [essaiCreneaux, setEssaiCreneaux] = useState(0);
  const [donnees, setDonnees] = useState<Donnees | null>(null);
  const [creneaux, setCreneaux] = useState<Creneaux | null>(null);
  const [choixPreinscription, setChoixPreinscription] = useState<string | null>(null);
  const [creneauChoisi, setCreneauChoisi] = useState("");
  const [reservation, setReservation] = useState<Reservation>({ statut: "choix" });

  const connecte = ready && user !== null;
  const cleDonnees = `${authVersion}-${essai}`;

  // Préinscriptions et rendez-vous du candidat.
  useEffect(() => {
    if (!connecte || !getAccessToken()) return;
    let annule = false;
    Promise.all([listerPreinscriptions(), listerMesRendezVous()])
      .then(([preinscriptions, rendezVous]) => {
        if (!annule) setDonnees({ cle: cleDonnees, statut: "pret", preinscriptions, rendezVous });
      })
      .catch((e) => !annule && setDonnees({ cle: cleDonnees, statut: "erreur", message: messageErreur(e) }));
    return () => {
      annule = true;
    };
  }, [connecte, cleDonnees]);

  const pret = donnees?.cle === cleDonnees && donnees.statut === "pret" ? donnees : null;
  const eligibles = pret ? pret.preinscriptions.filter(peutPrendreRendezVous) : [];
  const parDefaut =
    eligibles.find((p) => String(p.id) === preinscriptionInitiale)?.id ?? eligibles[0]?.id ?? null;
  const preinscriptionId = choixPreinscription ?? (parDefaut === null ? null : String(parDefaut));
  const preinscription = eligibles.find((p) => String(p.id) === preinscriptionId) ?? null;
  const rdvActif = preinscription && pret ? pret.rendezVous.find((r) => r.preinscription_id === preinscription.id && estActif(r)) : undefined;

  const cleCreneaux = `${preinscription?.id ?? ""}-${essaiCreneaux}`;
  const chercherCreneaux = Boolean(preinscription) && !rdvActif && reservation.statut !== "confirme";

  // Créneaux libres pour la préinscription choisie.
  useEffect(() => {
    if (!chercherCreneaux || !preinscription) return;
    let annule = false;
    listerCreneaux(preinscription.id)
      .then((liste) => !annule && setCreneaux({ cle: cleCreneaux, statut: "pret", liste }))
      .catch((e) => !annule && setCreneaux({ cle: cleCreneaux, statut: "erreur", message: messageErreur(e) }));
    return () => {
      annule = true;
    };
  }, [chercherCreneaux, preinscription, cleCreneaux]);

  const actualiser = useCallback(() => {
    setCreneauChoisi("");
    setEssaiCreneaux((n) => n + 1);
  }, []);

  if (!ready) return <Chargement texte="Chargement…" />;

  if (!connecte) {
    return (
      <section className="sc-cat-result" aria-labelledby="rdv-connexion">
        <h2 id="rdv-connexion">Connexion nécessaire</h2>
        <p className="sc-cat-muted">
          Connectez-vous avec le compte utilisé pour votre préinscription afin de voir les créneaux disponibles.
        </p>
        <div className="sc-actions">
          <button
            type="button"
            className="sc-btn sc-btn-primary"
            onClick={() => void requireAuth("Connectez-vous pour choisir un rendez-vous.")}
          >
            Se connecter
          </button>
        </div>
      </section>
    );
  }

  if (!donnees || donnees.cle !== cleDonnees) return <Chargement texte="Chargement de vos préinscriptions…" />;
  if (donnees.statut === "erreur") return <Erreur message={donnees.message} onRetry={() => setEssai((n) => n + 1)} />;

  if (reservation.statut === "confirme") {
    return <Confirmation rendezVous={reservation.rendezVous} />;
  }

  const autres = donnees.rendezVous;

  if (eligibles.length === 0) {
    const brouillon = donnees.preinscriptions.some((p) => p.statut === "brouillon");
    return (
      <>
        <section className="sc-cat-result" aria-labelledby="rdv-aucune">
          <h2 id="rdv-aucune">Aucune préinscription soumise</h2>
          <p className="sc-cat-muted">
            Le rendez-vous se choisit après la soumission de votre préinscription.
            {brouillon && " Vous avez un brouillon à terminer."}
          </p>
          <div className="sc-actions">
            <Link className="sc-btn sc-btn-primary" href="/preinscription">
              {brouillon ? "Terminer ma préinscription" : "Faire une préinscription"}
            </Link>
          </div>
        </section>
        <MesRendezVous liste={autres} />
      </>
    );
  }

  async function reserver(e: FormEvent) {
    e.preventDefault();
    if (!preinscription) return;
    if (!creneauChoisi) {
      setReservation({ statut: "erreur", message: "Choisissez un créneau." });
      return;
    }
    setReservation({ statut: "envoi" });
    try {
      const rdv = await reserverCreneau(preinscription.id, Number(creneauChoisi));
      setReservation({ statut: "confirme", rendezVous: rdv });
      setDonnees((d) => (d && d.statut === "pret" ? { ...d, rendezVous: [...d.rendezVous, rdv] } : d));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Créneau pris entre-temps (ou rendez-vous déjà en cours) : on recharge la liste.
        setReservation({ statut: "erreur", message: `${err.message} La liste des créneaux a été mise à jour.` });
        actualiser();
        if (/déjà un rendez-vous/.test(err.message)) setEssai((n) => n + 1);
      } else {
        setReservation({ statut: "erreur", message: messageErreur(err) });
      }
    }
  }

  const listeCreneaux = creneaux?.cle === cleCreneaux ? creneaux : null;
  const envoi = reservation.statut === "envoi";

  return (
    <>
      <form className="sc-cat-form" onSubmit={reserver} noValidate>
        <label className="sc-field sc-field-wide">
          <span>Préinscription concernée</span>
          <select
            value={preinscriptionId ?? ""}
            onChange={(e) => {
              setChoixPreinscription(e.target.value);
              setCreneauChoisi("");
              setReservation({ statut: "choix" });
            }}
          >
            {eligibles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.formation_nom ?? `Formation ${p.formation_id}`} ({libelleStatut(p.statut).toLowerCase()})
              </option>
            ))}
          </select>
        </label>

        {rdvActif ? (
          <div className="sc-field-wide sc-cat-result" role="status">
            <p>
              Vous avez déjà un rendez-vous pour cette préinscription : <strong>{formaterJour(rdvActif.date_heure)}</strong>,{" "}
              {formaterPlage(rdvActif.date_heure, rdvActif.fin)}.
            </p>
            <p className="sc-cat-badge" data-niveau={rdvActif.statut === "confirme" ? "forte" : undefined}>
              {libelleStatutRdv(rdvActif.statut)}
            </p>
          </div>
        ) : !listeCreneaux ? (
          <div className="sc-field-wide">
            <Chargement texte="Recherche des créneaux disponibles…" />
          </div>
        ) : listeCreneaux.statut === "erreur" ? (
          <div className="sc-field-wide sc-banner sc-banner-error" role="alert">
            <p>Impossible de charger les créneaux. {listeCreneaux.message}</p>
            <button type="button" className="sc-btn sc-btn-line" onClick={actualiser}>
              Réessayer
            </button>
          </div>
        ) : listeCreneaux.liste.length === 0 ? (
          <div className="sc-field-wide">
            <p className="sc-cat-muted">
              Aucun créneau libre pour le moment. Le service des admissions en ajoute régulièrement : revenez plus tard.
            </p>
            <div className="sc-actions">
              <button type="button" className="sc-btn sc-btn-line" onClick={actualiser}>
                Actualiser les créneaux
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="sc-field-wide" role="radiogroup" aria-label="Créneaux disponibles">
              {grouperParJour(listeCreneaux.liste).map((groupe) => (
                <div key={groupe.jour} className="sc-rdv-jour">
                  <p className="sc-cat-sub">{groupe.jour}</p>
                  <ul className="sc-cat-grid">
                    {groupe.creneaux.map((c) => (
                      <li key={c.id} className="sc-cat-card">
                        <label className="sc-check">
                          <input
                            type="radio"
                            name="creneau"
                            value={c.id}
                            checked={creneauChoisi === String(c.id)}
                            onChange={(e) => {
                              setCreneauChoisi(e.target.value);
                              if (reservation.statut === "erreur") setReservation({ statut: "choix" });
                            }}
                          />
                          <span>
                            <strong>{formaterPlage(c.debut, c.fin)}</strong>
                            {c.lieu_ou_lien && <span className="sc-cat-meta"> · {c.lieu_ou_lien}</span>}
                          </span>
                        </label>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
            <div className="sc-actions">
              <button type="submit" className="sc-btn sc-btn-primary" disabled={!creneauChoisi || envoi}>
                {envoi ? "Réservation en cours…" : "Réserver ce créneau"}
              </button>
              <button type="button" className="sc-btn sc-btn-line" onClick={actualiser} disabled={envoi}>
                Actualiser les créneaux
              </button>
            </div>
          </>
        )}
      </form>

      {reservation.statut === "erreur" && (
        <div className="sc-banner sc-banner-error" role="alert">
          <p>{reservation.message}</p>
        </div>
      )}
      <MesRendezVous liste={autres} />
    </>
  );
}

function Lieu({ valeur }: { valeur: string | null }) {
  if (!valeur) return <>À préciser par le responsable</>;
  return /^https?:\/\//.test(valeur) ? (
    <a href={valeur} target="_blank" rel="noreferrer">
      {valeur}
    </a>
  ) : (
    <>{valeur}</>
  );
}

function Confirmation({ rendezVous: r }: { rendezVous: RendezVous }) {
  return (
    <section className="sc-cat-result" aria-labelledby="rdv-titre" role="status">
      <h2 id="rdv-titre">Rendez-vous réservé</h2>
      <p className="sc-cat-badge" data-niveau={r.statut === "confirme" ? "forte" : undefined}>
        {libelleStatutRdv(r.statut)}
      </p>
      <div className="sc-cat-tablewrap">
        <table className="sc-cat-table">
          <tbody>
            {r.formation_nom && (
              <tr>
                <th scope="row">Formation</th>
                <td>{r.formation_nom}</td>
              </tr>
            )}
            <tr>
              <th scope="row">Date</th>
              <td>{formaterJour(r.date_heure)}</td>
            </tr>
            <tr>
              <th scope="row">Horaire</th>
              <td>{formaterPlage(r.date_heure, r.fin)}</td>
            </tr>
            <tr>
              <th scope="row">Lieu ou lien</th>
              <td>
                <Lieu valeur={r.lieu_ou_lien} />
              </td>
            </tr>
            {r.responsable_nom && (
              <tr>
                <th scope="row">Responsable</th>
                <td>{r.responsable_nom}</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="sc-cat-muted">
        Le créneau vous est réservé. Le responsable des admissions doit encore confirmer le rendez-vous.
      </p>
      <div className="sc-actions">
        <Link className="sc-btn sc-btn-primary" href="/">
          Retour à l&apos;assistant
        </Link>
        <Link className="sc-btn sc-btn-line" href="/formations">
          Retour au catalogue
        </Link>
      </div>
    </section>
  );
}

function MesRendezVous({ liste }: { liste: RendezVous[] }) {
  if (liste.length === 0) return null;
  const tries = [...liste].sort((a, b) => Date.parse(b.date_heure) - Date.parse(a.date_heure));
  return (
    <details className="sc-details">
      <summary>Mes rendez-vous ({liste.length})</summary>
      <ul className="sc-cat-list">
        {tries.map((r) => (
          <li key={r.id}>
            <strong>{formaterJour(r.date_heure)}</strong>, {formaterPlage(r.date_heure, r.fin)}
            {r.formation_nom ? ` · ${r.formation_nom}` : ""} : {libelleStatutRdv(r.statut).toLowerCase()}
          </li>
        ))}
      </ul>
    </details>
  );
}