"use client";

import { useState, type FormEvent } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ApiError } from "@/src/lib/api";
import { getMe, login, register } from "@/src/lib/auth";
import {
  accepterRattachement,
  getApercuRattachement,
  type RattachementApercu,
} from "@/src/lib/rattachement";
import { clearStoredGuestConversations } from "@/src/lib/conversation";

export type AuthMode = "signin" | "signup";
export type AuthResult = { attached: number };

type AuthFlowProps = {
  initialMode?: AuthMode;
  /** Pourquoi on demande de s'identifier (démarche en cours). */
  reason?: string;
  onSuccess: (result: AuthResult) => void;
  onCancel?: () => void;
};

function messageErreur(error: unknown, mode: AuthMode): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return "Le serveur ne répond pas. Réessayez dans un instant.";
    if (error.status === 401) return "Email ou mot de passe incorrect.";
    if (error.status === 409) return "Un compte existe déjà avec cet email. Connectez-vous.";
    return error.message;
  }
  return mode === "signin" ? "Connexion impossible." : "Création du compte impossible.";
}

function pluriel(n: number, mot: string): string {
  return `${n} ${mot}${n > 1 ? "s" : ""}`;
}

export function AuthFlow({ initialMode = "signin", reason, onSuccess, onCancel }: AuthFlowProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [step, setStep] = useState<"form" | "rattachement">("form");
  const [prenom, setPrenom] = useState("");
  const [nom, setNom] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rgpd, setRgpd] = useState(false); // jamais pré-coché : le consentement doit être explicite
  const [accord, setAccord] = useState(false);
  const [apercu, setApercu] = useState<RattachementApercu | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (mode === "signup" && !rgpd) {
      setError("Acceptez le traitement de vos données pour créer un compte.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "signin") {
        await login(email.trim(), password);
      } else {
        await register({
          email: email.trim(),
          mot_de_passe: password,
          nom: nom.trim(),
          prenom: prenom.trim(),
          consentement_rgpd: rgpd,
        });
      }

      try {
        const me = await getMe();
        if (me.role?.toLowerCase().trim() === "responsable") {
          // Le responsable n'a pas de conversation visiteur à rattacher : il rejoint son espace,
          // sauf s'il s'est connecté depuis une page de cet espace (il y reste).
          onSuccess({ attached: 0 });
          if (!/^\/(backoffice|dashboard)(\/|$)/.test(pathname ?? "")) router.push("/backoffice");
          return;
        }
      } catch {
        // pas bloquant : on poursuit le flux classique
      }

      let proposition: RattachementApercu | null = null;
      try {
        proposition = await getApercuRattachement();
      } catch {
        proposition = null; // pas bloquant : le compte est déjà ouvert
      }
      if (proposition) {
        setApercu(proposition);
        setStep("rattachement");
      } else {
        onSuccess({ attached: 0 });
      }
    } catch (err) {
      setError(messageErreur(err, mode));
    } finally {
      setBusy(false);
    }
  }

  async function handleAccept() {
    setError(null);
    setBusy(true);
    try {
      const count = await accepterRattachement();
      onSuccess({ attached: count });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "L'association a échoué. Réessayez.");
    } finally {
      setBusy(false);
    }
  }

  if (step === "rattachement" && apercu) {
    return (
      <div className="sc-auth">
        <h2 id="sc-auth-title" className="sc-auth-title">
          Garder votre conversation ?
        </h2>
        <p className="sc-auth-lead">
          Vous avez discuté en tant que visiteur :{" "}
          <strong>{pluriel(apercu.nb_conversations, "conversation")}</strong> et{" "}
          <strong>{pluriel(apercu.nb_messages, "message")}</strong>. Elles disparaîtront avec votre
          session, sauf si vous les associez à votre compte pour poursuivre votre parcours.
        </p>
        <label className="sc-check">
          <input type="checkbox" checked={accord} onChange={(e) => setAccord(e.target.checked)} />
          <span>J&apos;accepte d&apos;associer mes conversations de visiteur à mon compte.</span>
        </label>
        {error && (
          <p role="alert" className="sc-form-error">
            {error}
          </p>
        )}
        <div className="sc-actions">
          <button type="button" className="sc-btn sc-btn-primary" disabled={!accord || busy} onClick={handleAccept}>
            {busy ? "Association…" : "Associer ma conversation"}
          </button>
          <button type="button" className="sc-btn sc-btn-quiet" disabled={busy} onClick={() => {
            clearStoredGuestConversations();
            onSuccess({ attached: 0 });
            }}>
              Continuer sans l&apos;associer
          </button>

        </div>
      </div>
    );
  }

  return (
    <form className="sc-auth" onSubmit={handleSubmit} noValidate={false}>
      <h2 id="sc-auth-title" className="sc-auth-title">
        {mode === "signin" ? "Se connecter" : "Créer un compte"}
      </h2>
      <p className="sc-auth-lead">
        {reason ??
          "Vous pouvez continuer à discuter sans compte. Un compte devient utile pour une démarche personnelle, comme la préinscription."}{" "}
        Votre conversation en cours reste disponible.
      </p>

      <div className="sc-switch" role="group" aria-label="Type d'accès">
        <button type="button" aria-pressed={mode === "signin"} onClick={() => setMode("signin")}>
          J&apos;ai déjà un compte
        </button>
        <button type="button" aria-pressed={mode === "signup"} onClick={() => setMode("signup")}>
          Je suis nouveau
        </button>
      </div>

      {mode === "signup" && (
        <div className="sc-field-row">
          <div className="sc-field">
            <label htmlFor="sc-prenom">Prénom</label>
            <input id="sc-prenom" value={prenom} onChange={(e) => setPrenom(e.target.value)} autoComplete="given-name" required />
          </div>
          <div className="sc-field">
            <label htmlFor="sc-nom">Nom</label>
            <input id="sc-nom" value={nom} onChange={(e) => setNom(e.target.value)} autoComplete="family-name" required />
          </div>
        </div>
      )}

      <div className="sc-field">
        <label htmlFor="sc-email">Adresse email</label>
        <input
          id="sc-email"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          placeholder="prenom.nom@exemple.tn"
          required
        />
      </div>

      <div className="sc-field">
        <label htmlFor="sc-password">Mot de passe</label>
        <input
          id="sc-password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={mode === "signin" ? "current-password" : "new-password"}
          minLength={mode === "signup" ? 8 : undefined}
          aria-describedby={mode === "signup" ? "sc-password-help" : undefined}
          required
        />
        {mode === "signup" && <small id="sc-password-help">8 caractères minimum.</small>}
      </div>

      {mode === "signup" && (
        <label className="sc-check">
          <input type="checkbox" checked={rgpd} onChange={(e) => setRgpd(e.target.checked)} />
          <span>J&apos;accepte que mes données soient traitées pour gérer mon dossier de candidature.</span>
        </label>
      )}

      {error && (
        <p role="alert" className="sc-form-error">
          {error}
        </p>
      )}

      <div className="sc-actions">
        <button type="submit" className="sc-btn sc-btn-primary" disabled={busy}>
          {busy ? "Un instant…" : mode === "signin" ? "Se connecter" : "Créer mon compte"}
        </button>
        {onCancel && (
          <button type="button" className="sc-btn sc-btn-quiet" onClick={onCancel}>
            Plus tard
          </button>
        )}
      </div>
    </form>
  );
}
