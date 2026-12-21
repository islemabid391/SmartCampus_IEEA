"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type InputHTMLAttributes } from "react";
import { useAuth } from "@/src/components/auth/AuthProvider";
import { useCatalogue } from "@/src/components/catalogue/useCatalogue";
import { Chargement, Erreur } from "@/src/components/catalogue/Etats";
import { getAccessToken } from "@/src/lib/auth";
import { formaterDate, libelleCycle, messageErreur, type FormationResume } from "@/src/lib/catalogue";
import {
  creerPreinscription,
  formaterDateCourte,
  LIBELLES,
  libelleNiveau,
  libelleStatut,
  listerPreinscriptions,
  modifierPreinscription,
  MOTIVATION_MAX,
  NIVEAUX_ETUDES,
  peutPrendreRendezVous,
  SAISIE_VIDE,
  saisieDepuis,
  soumettrePreinscription,
  verifierSaisie,
  versInformations,
  type Champ,
  type Preinscription,
  type Saisie,
} from "@/src/lib/preinscription";

type Etape =
  | { nom: "saisie" }
  | { nom: "recap" }
  | { nom: "envoi"; depuis: "saisie" | "recap" }
  | { nom: "confirmation"; preinscription: Preinscription };

type Erreurs = Partial<Record<Champ | "formation", string>>;

const RAISON_CONNEXION = "Connectez-vous pour enregistrer et soumettre votre préinscription.";

export function PreinscriptionForm({ formationInitiale }: { formationInitiale?: string }) {
  const { etat: catalogue, recharger } = useCatalogue();
  const { authVersion, requireAuth } = useAuth();

  const [formationId, setFormationId] = useState(formationInitiale ?? "");
  const [saisie, setSaisie] = useState<Saisie>(SAISIE_VIDE);
  const [erreurs, setErreurs] = useState<Erreurs>({});
  const [existantes, setExistantes] = useState<Preinscription[]>([]);
  const [etape, setEtape] = useState<Etape>({ nom: "saisie" });
  const [consentement, setConsentement] = useState(false);
  const [message, setMessage] = useState<{ type: "erreur" | "ok"; texte: string } | null>(null);

  const formationRef = useRef(formationId);
  const modifie = useRef(false);

  // Préinscriptions déjà commencées : un brouillon est repris, une demande soumise est signalée.
  useEffect(() => {
    if (!getAccessToken()) return;
    let annule = false;
    listerPreinscriptions()
      .then((liste) => {
        if (annule) return;
        setExistantes(liste);
        const brouillon = liste.find((p) => p.formation_id === Number(formationRef.current) && p.statut === "brouillon");
        if (brouillon && !modifie.current) setSaisie(saisieDepuis(brouillon));
      })
      .catch(() => {
        /* la liste n'est qu'une aide : la soumission vérifie de nouveau */
      });
    return () => {
      annule = true;
    };
  }, [authVersion]);

  if (catalogue.statut === "chargement") return <Chargement texte="Chargement des formations…" />;
  if (catalogue.statut === "erreur") return <Erreur message={catalogue.message} onRetry={recharger} />;

  const formations = catalogue.formations;
  const formation = formations.find((f) => String(f.id) === formationId) ?? null;
  const existante = formation ? existantes.find((p) => p.formation_id === formation.id) : undefined;
  const dejaSoumise = existante && existante.statut !== "brouillon" ? existante : undefined;

  function choisirFormation(id: string) {
    setFormationId(id);
    formationRef.current = id;
    setErreurs((e) => ({ ...e, formation: undefined }));
    setMessage(null);
    const brouillon = existantes.find((p) => String(p.formation_id) === id && p.statut === "brouillon");
    if (brouillon && !modifie.current) setSaisie(saisieDepuis(brouillon));
  }

  function changer(champ: Champ, valeur: string) {
    modifie.current = true;
    setSaisie((s) => ({ ...s, [champ]: valeur }));
    if (erreurs[champ]) setErreurs((e) => ({ ...e, [champ]: undefined }));
  }

  function controler(complet: boolean): boolean {
    const trouvees: Erreurs = verifierSaisie(saisie);
    if (!complet) {
      // Brouillon : seuls les champs remplis doivent être valides.
      for (const champ of Object.keys(trouvees) as Champ[]) {
        if (trouvees[champ] === "À renseigner") delete trouvees[champ];
      }
    }
    if (!formation) trouvees.formation = "Choisissez une formation.";
    setErreurs(trouvees);
    return Object.keys(trouvees).length === 0;
  }

  function verifier(e: FormEvent) {
    e.preventDefault();
    setMessage(null);
    if (!controler(true)) {
      setMessage({ type: "erreur", texte: "Certaines informations sont manquantes ou invalides." });
      return;
    }
    setConsentement(false);
    setEtape({ nom: "recap" });
  }

  /** Crée le brouillon ou met à jour celui qui existe déjà pour cette formation. */
  async function enregistrer(f: FormationResume): Promise<Preinscription | null> {
    const liste = await listerPreinscriptions();
    setExistantes(liste);
    const deja = liste.find((p) => p.formation_id === f.id);
    if (deja && deja.statut !== "brouillon") {
      setMessage({
        type: "erreur",
        texte: `Vous avez déjà soumis une préinscription pour cette formation (statut : ${libelleStatut(deja.statut).toLowerCase()}).`,
      });
      setEtape({ nom: "saisie" });
      return null;
    }
    const infos = versInformations(saisie);
    const p = deja ? await modifierPreinscription(deja.id, infos) : await creerPreinscription(f.id, infos);
    setExistantes((l) => [...l.filter((x) => x.id !== p.id), p]);
    return p;
  }

  async function enregistrerBrouillon() {
    setMessage(null);
    if (!formation || !controler(false)) {
      setMessage({ type: "erreur", texte: "Corrigez les informations signalées avant d'enregistrer." });
      return;
    }
    if (!(await requireAuth(RAISON_CONNEXION))) return;
    setEtape({ nom: "envoi", depuis: "saisie" });
    try {
      const p = await enregistrer(formation);
      if (p) {
        setMessage({ type: "ok", texte: "Brouillon enregistré. Vous pourrez le compléter plus tard." });
        setEtape({ nom: "saisie" });
      }
    } catch (err) {
      setMessage({ type: "erreur", texte: messageErreur(err) });
      setEtape({ nom: "saisie" });
    }
  }

  async function soumettre() {
    if (!formation || !consentement) return;
    setMessage(null);
    if (!(await requireAuth(RAISON_CONNEXION))) {
      setMessage({ type: "erreur", texte: "Connectez-vous pour soumettre votre préinscription." });
      return;
    }
    setEtape({ nom: "envoi", depuis: "recap" });
    try {
      const p = await enregistrer(formation);
      if (!p) return;
      if (p.champs_manquants.length > 0) {
        setErreurs(Object.fromEntries(p.champs_manquants.map((c) => [c, "À renseigner"])));
        setMessage({ type: "erreur", texte: "Certaines informations obligatoires manquent encore." });
        setEtape({ nom: "saisie" });
        return;
      }
      const soumise = await soumettrePreinscription(p.id);
      setExistantes((l) => [...l.filter((x) => x.id !== soumise.id), soumise]);
      setEtape({ nom: "confirmation", preinscription: soumise });
    } catch (err) {
      setMessage({ type: "erreur", texte: messageErreur(err) });
      setEtape({ nom: "recap" });
    }
  }

  if (etape.nom === "confirmation") {
    return <Confirmation preinscription={etape.preinscription} formation={formation} />;
  }

  const enCours = etape.nom === "envoi";
  const bandeau = message && (
    <div className={`sc-banner ${message.type === "ok" ? "sc-banner-ok" : "sc-banner-error"}`} role={message.type === "ok" ? "status" : "alert"}>
      <p>{message.texte}</p>
    </div>
  );

  if (etape.nom === "recap" || (etape.nom === "envoi" && etape.depuis === "recap")) {
    return (
      <>
        <p className="sc-cat-kicker">Étape 2 sur 3 · Récapitulatif</p>
        <Recapitulatif saisie={saisie} formation={formation} />
        <label className="sc-check">
          <input type="checkbox" checked={consentement} onChange={(e) => setConsentement(e.target.checked)} />
          <span>
            Je certifie l&apos;exactitude de ces informations et j&apos;accepte qu&apos;elles soient transmises au
            service des admissions pour l&apos;étude de ma candidature.
          </span>
        </label>
        <p className="sc-cat-muted">Une fois soumise, la préinscription ne peut plus être modifiée.</p>
        <div className="sc-actions">
          <button type="button" className="sc-btn sc-btn-primary" onClick={soumettre} disabled={!consentement || enCours}>
            {enCours ? "Envoi en cours…" : "Soumettre ma préinscription"}
          </button>
          <button type="button" className="sc-btn sc-btn-line" onClick={() => setEtape({ nom: "saisie" })} disabled={enCours}>
            Modifier mes informations
          </button>
        </div>
        {bandeau}
      </>
    );
  }

  const erreurDe = (champ: Champ | "formation") =>
    erreurs[champ] ? (
      <small className="sc-cat-missing" role="alert">
        {erreurs[champ]}
      </small>
    ) : null;

  const texte = (champ: Champ, props: InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="sc-field">
      <span>{LIBELLES[champ]}</span>
      <input
        value={saisie[champ]}
        onChange={(e) => changer(champ, e.target.value)}
        aria-invalid={Boolean(erreurs[champ])}
        {...props}
      />
      {erreurDe(champ)}
    </label>
  );

  return (
    <>
      <p className="sc-cat-kicker">Étape 1 sur 3 · Formation et informations</p>
      <form className="sc-cat-form" onSubmit={verifier} noValidate>
        <label className="sc-field sc-field-wide">
          <span>Formation choisie</span>
          <select value={formationId} onChange={(e) => choisirFormation(e.target.value)} aria-invalid={Boolean(erreurs.formation)}>
            <option value="">Choisir…</option>
            {formations.map((f) => (
              <option key={f.id} value={f.id}>
                {f.nom} ({f.etablissement.code}, {libelleCycle(f.cycle).toLowerCase()})
              </option>
            ))}
          </select>
          {erreurDe("formation")}
        </label>

        {dejaSoumise ? (
          <div className="sc-field-wide sc-cat-result" role="status">
            <p>
              Vous avez déjà soumis une préinscription pour cette formation
              {dejaSoumise.date_soumission ? ` le ${formaterDate(dejaSoumise.date_soumission)}` : ""} (statut :{" "}
              {libelleStatut(dejaSoumise.statut).toLowerCase()}).
            </p>
            <div className="sc-actions">
              {peutPrendreRendezVous(dejaSoumise) && (
                <Link className="sc-btn sc-btn-primary" href={`/rendez-vous?preinscription=${dejaSoumise.id}`}>
                  Choisir un rendez-vous
                </Link>
              )}
              <Link className="sc-btn sc-btn-line" href="/formations">
                Voir les autres formations
              </Link>
            </div>
          </div>
        ) : (
          <>
            <p className="sc-cat-muted sc-field-wide">
              Tous les champs sont obligatoires, sauf mention « facultatif ».
              {existante && " Votre brouillon enregistré a été repris."}
            </p>
            {texte("telephone", { type: "tel", autoComplete: "tel", maxLength: 30, placeholder: "Ex. +216 20 123 456" })}
            {texte("date_naissance", { type: "date", autoComplete: "bday" })}
            {texte("nationalite", { maxLength: 80, placeholder: "Ex. tunisienne" })}
            {texte("ville", { maxLength: 100, autoComplete: "address-level2" })}

            <label className="sc-field">
              <span>{LIBELLES.niveau_etudes}</span>
              <select
                value={saisie.niveau_etudes}
                onChange={(e) => changer("niveau_etudes", e.target.value)}
                aria-invalid={Boolean(erreurs.niveau_etudes)}
              >
                <option value="">Choisir…</option>
                {NIVEAUX_ETUDES.map((n) => (
                  <option key={n.valeur} value={n.valeur}>
                    {n.libelle}
                  </option>
                ))}
              </select>
              {erreurDe("niveau_etudes")}
            </label>

            {texte("diplome_obtenu", { maxLength: 200, placeholder: "Ex. Baccalauréat mathématiques" })}
            {texte("etablissement_origine", { maxLength: 200, placeholder: "Lycée, faculté ou institut" })}
            {texte("annee_obtention", { inputMode: "numeric", maxLength: 4, placeholder: "Ex. 2026" })}
            {texte("moyenne", { inputMode: "decimal", maxLength: 5, placeholder: "Ex. 14,5" })}

            <label className="sc-field sc-field-wide">
              <span>{LIBELLES.motivation}</span>
              <textarea
                rows={4}
                value={saisie.motivation}
                maxLength={MOTIVATION_MAX}
                onChange={(e) => changer("motivation", e.target.value)}
                aria-invalid={Boolean(erreurs.motivation)}
                placeholder="Pourquoi cette formation ? Quel projet professionnel ?"
              />
              <small>
                {saisie.motivation.length} / {MOTIVATION_MAX} caractères
              </small>
              {erreurDe("motivation")}
            </label>

            <div className="sc-actions">
              <button type="submit" className="sc-btn sc-btn-primary" disabled={enCours}>
                Vérifier le récapitulatif
              </button>
              <button type="button" className="sc-btn sc-btn-line" onClick={enregistrerBrouillon} disabled={enCours}>
                {enCours ? "Enregistrement…" : "Enregistrer le brouillon"}
              </button>
            </div>
          </>
        )}
      </form>
      {bandeau}
    </>
  );
}

function Recapitulatif({ saisie, formation }: { saisie: Saisie; formation: FormationResume | null }) {
  const lignes: [string, string][] = [
    ["Formation", formation ? `${formation.nom} (${formation.etablissement.nom})` : ""],
    [LIBELLES.telephone, saisie.telephone.trim()],
    [LIBELLES.date_naissance, formaterDateCourte(saisie.date_naissance)],
    [LIBELLES.nationalite, saisie.nationalite.trim()],
    ["Ville", saisie.ville.trim() || "Non renseignée"],
    [LIBELLES.niveau_etudes, libelleNiveau(saisie.niveau_etudes)],
    [LIBELLES.diplome_obtenu, saisie.diplome_obtenu.trim()],
    [LIBELLES.etablissement_origine, saisie.etablissement_origine.trim()],
    [LIBELLES.annee_obtention, saisie.annee_obtention.trim()],
    ["Moyenne obtenue", `${saisie.moyenne.trim().replace(".", ",")} / 20`],
    ["Motivation", saisie.motivation.trim() || "Non renseignée"],
  ];
  return (
    <section className="sc-cat-result" aria-labelledby="recap-titre">
      <h2 id="recap-titre">Récapitulatif de votre préinscription</h2>
      <div className="sc-cat-tablewrap">
        <table className="sc-cat-table">
          <tbody>
            {lignes.map(([libelle, valeur]) => (
              <tr key={libelle}>
                <th scope="row">{libelle}</th>
                <td>{valeur}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Confirmation({ preinscription: p, formation }: { preinscription: Preinscription; formation: FormationResume | null }) {
  return (
    <>
      <p className="sc-cat-kicker">Étape 3 sur 3 · Confirmation</p>
      <section className="sc-cat-result" aria-labelledby="conf-titre" role="status">
        <h2 id="conf-titre">Préinscription soumise</h2>
        <p className="sc-cat-badge" data-niveau="forte">
          {libelleStatut(p.statut)}
        </p>
        <p>
          Votre préinscription à la formation <strong>{p.formation_nom ?? formation?.nom}</strong> a bien été
          envoyée{p.date_soumission ? ` le ${formaterDate(p.date_soumission)}` : ""}. Le service des admissions va
          l&apos;étudier.
        </p>
        <p className="sc-cat-muted">Étape suivante : choisissez un créneau pour votre entretien.</p>
        <div className="sc-actions">
          <Link className="sc-btn sc-btn-primary" href={`/rendez-vous?preinscription=${p.id}`}>
            Choisir un rendez-vous
          </Link>
          <Link className="sc-btn sc-btn-line" href="/formations">
            Retour au catalogue
          </Link>
        </div>
      </section>
    </>
  );
}