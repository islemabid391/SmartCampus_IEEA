"use client";

import { BotAvatar, UserAvatar } from "@/src/components/ui/Avatar";
import { StarMark } from "@/src/components/ui/StarMark";
import type { UtilisateurProfil } from "@/src/lib/auth";
import type { AuthMode } from "@/src/components/auth/AuthFlow";
import { RichText } from "./RichText";
import { nettoyerTexteReponse, sourceChipLabel } from "./sources";
import type { Turn } from "./useChat";

const PUCES_RAPIDES = [
  { label: "Bac informatique", question: "J'ai un bac informatique. Quelles formations me conseillez-vous ?" },
  { label: "Bac technique", question: "J'ai un bac technique. Quelles sont mes options ?" },
  { label: "Bac mathématiques", question: "J'ai un bac mathématiques. Quelles formations puis-je suivre ?" },
  { label: "Cycle ingénieur IIT", question: "Quelles sont les filières du cycle ingénieur de l'IIT ?" },
  { label: "Business à l'ISB", question: "Quelles formations en management et business propose l'ISB ?" },
  { label: "Demande d'équivalence", question: "Comment faire une demande d'équivalence ?" },
];

function nettoyerLibellesIsa(texte: string): string {
  return texte
    .replace(
      /\bISA\s*\(\s*Institut\s+Sup[ée]rieur\s+d['’]Administration[^)]*\)/gi,
      "ISA (International School of Architecture)"
    )
    .replace(
      /Institut\s+Sup[ée]rieur\s+d['’]Administration/gi,
      "International School of Architecture"
    );
}

type TranscriptProps = {
  turns: Turn[];
  booting: boolean;
  user: UtilisateurProfil | null;
  initial: string;
  activeSource: { turnId: string; index: number } | null;
  onSuggest: (text: string) => void;
  onOpenSource: (turnId: string, index: number) => void;
  onRetry: (turnId: string) => void;
  onNew: () => void;
  onAuth: (mode: AuthMode, reason: string) => void;
};

function Welcome({ onSuggest }: { onSuggest: (text: string) => void }) {
  return (
    <section className="sc-welcome" aria-label="Bienvenue">
      <article className="sc-msg" data-role="assistant">
        <BotAvatar />
        <div className="sc-bubble">
          <span className="sc-sr-only">Assistant : </span>
          <p>
            <strong>Ahlan bik !</strong> Je suis l&apos;assistant d&apos;orientation de SmartCampus. Que vous visiez
            l&apos;ingénierie (IIT), le business (ISB) ou l&apos;architecture (ISA), je vous aide à trouver votre voie,
            en français, en tunisien ou en arabizi, en m&apos;appuyant sur les documents officiels.
          </p>
          <p>Quel est votre bac ou votre domaine d&apos;intérêt ?</p>
        </div>
      </article>
      <ul className="sc-quick" aria-label="Exemples de questions">
        {PUCES_RAPIDES.map((puce) => (
          <li key={puce.label}>
            <button type="button" onClick={() => onSuggest(puce.question)}>
              {puce.label}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Transcript({
  turns,
  booting,
  user,
  initial,
  activeSource,
  onSuggest,
  onOpenSource,
  onRetry,
  onNew,
  onAuth,
}: TranscriptProps) {
  if (booting) {
    return (
      <div className="sc-transcript" aria-busy="true">
        <p className="sc-booting">
          <StarMark size={16} spin /> Chargement de vos conversations…
        </p>
      </div>
    );
  }

  if (turns.length === 0) {
    return (
      <div className="sc-transcript">
        <Welcome onSuggest={onSuggest} />
      </div>
    );
  }

  return (
    <div className="sc-transcript" role="log" aria-live="polite" aria-relevant="additions">
      {turns.map((turn) => {
        if (turn.role === "user") {
          return (
            <article className="sc-msg" data-role="user" key={turn.id}>
              <div className="sc-bubble">
                <span className="sc-sr-only">Vous : </span>
                <p className="sc-user-text" dir="auto">
                  {turn.text}
                </p>
              </div>
              <UserAvatar initial={initial} />
            </article>
          );
        }

        if (turn.status === "pending") {
          return (
            <article className="sc-msg" data-role="assistant" data-state="pending" aria-busy="true" key={turn.id}>
              <BotAvatar />
              <div className="sc-bubble">
                <span className="sc-sr-only">Assistant : </span>
                <p className="sc-thinking">
                  <StarMark size={18} spin /> Consultation des documents officiels…
                </p>
              </div>
            </article>
          );
        }

        if (turn.status === "error" && turn.erreur) {
          return (
            <article className="sc-msg" data-role="assistant" data-state="error" key={turn.id}>
              <BotAvatar />
              <div className="sc-bubble">
                <div className="sc-notice sc-notice-error" role="alert">
                  <p className="sc-notice-title">{turn.erreur.titre}</p>
                  <p>{turn.erreur.detail}</p>
                  <div className="sc-actions">
                    {turn.erreur.action === "reessayer" && (
                      <button type="button" className="sc-btn sc-btn-line" onClick={() => onRetry(turn.id)}>
                        Réessayer
                      </button>
                    )}
                    {turn.erreur.action === "nouvelle" && (
                      <button type="button" className="sc-btn sc-btn-line" onClick={onNew}>
                        Nouvelle conversation
                      </button>
                    )}
                  </div>
                  {turn.erreur.technique && (
                    <details className="sc-details sc-details-error">
                      <summary>Détails techniques</summary>
                      <p>{turn.erreur.technique}</p>
                    </details>
                  )}
                </div>
              </div>
            </article>
          );
        }

        // Quand le Backend déclare qu'aucune source fiable n'a été trouvée, on n'affiche aucune source,
        // même si une liste de passages a été transmise : elle ne justifie pas la réponse.
        const sources = turn.sourceFiable === false ? [] : (turn.sources ?? []);
        const state = turn.precision
          ? "precision"
          : sources.length > 0
            ? "sourced"
            : turn.sourceFiable === false
              ? "unsourced"
              : "plain";

        const texteAffichage = nettoyerLibellesIsa(nettoyerTexteReponse(turn.text));

        return (
          <article className="sc-msg" data-role="assistant" data-state={state} key={turn.id}>
            <BotAvatar />
            <div className="sc-bubble">
              <span className="sc-sr-only">Assistant : </span>
              <RichText
                text={texteAffichage}
                citations={
                  sources.length > 0
                    ? { count: sources.length, onOpen: (index) => onOpenSource(turn.id, index) }
                    : undefined
                }
              />

              {turn.tronquee && (
                <p className="sc-note sc-note-unsourced">La réponse a été raccourcie. Demandez la suite si besoin.</p>
              )}

              {turn.precision && (
                <p className="sc-note sc-note-precision">
                  L&apos;assistant a besoin d&apos;une précision pour répondre. Écrivez votre réponse ci-dessous.
                </p>
              )}

              {sources.length > 0 && (
                <div className="sc-sources">
                  <p className="sc-sources-title">
                    <StarMark size={12} /> Sources officielles
                  </p>
                  <ul>
                    {sources.map((source, index) => {
                      const active = activeSource?.turnId === turn.id && activeSource.index === index;
                      return (
                        <li key={`${source.document_id ?? "s"}-${source.version_id ?? ""}-${index}`}>
                          <button
                            type="button"
                            className="sc-chip"
                            aria-pressed={active}
                            onClick={() => onOpenSource(turn.id, index)}
                          >
                            <span className="sc-chip-n" aria-hidden="true">
                              {index + 1}
                            </span>
                            <span>{sourceChipLabel(source)}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {sources.length === 0 && turn.sourceFiable === false && !turn.precision && (
                <p className="sc-note sc-note-unsourced">
                  Aucune source officielle n&apos;a été trouvée pour cette réponse. Vérifiez l&apos;information auprès
                  de l&apos;établissement avant de vous y fier.
                </p>
              )}

              {turn.demarche && !user && (
                <div className="sc-invite">
                  <p>
                    Cette démarche nécessite un compte. Si vous l&apos;acceptez, votre conversation en cours sera
                    associée à votre profil pour que vous puissiez continuer.
                  </p>
                  <div className="sc-actions">
                    <button
                      type="button"
                      className="sc-btn sc-btn-primary"
                      onClick={() => onAuth("signup", "Pour poursuivre votre démarche, créez un compte.")}
                    >
                      Créer un compte
                    </button>
                    <button
                      type="button"
                      className="sc-btn sc-btn-line"
                      onClick={() => onAuth("signin", "Pour poursuivre votre démarche, connectez-vous.")}
                    >
                      Se connecter
                    </button>
                  </div>
                </div>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
