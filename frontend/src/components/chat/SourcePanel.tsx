"use client";

import { useEffect } from "react";
import type { SourceItem } from "@/src/lib/conversation";
import { StarMark } from "@/src/components/ui/StarMark";
import { RichText } from "./RichText";
import { citationLisible, sourceHost, sourcePages, sourceTitle, sourceType, sourceUrl } from "./sources";

type SourcePanelProps = {
  source: SourceItem;
  onClose: () => void;
};

export function SourcePanel({ source, onClose }: SourcePanelProps) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const type = sourceType(source);
  const pages = sourcePages(source);
  const url = sourceUrl(source);
  const emplacement = [pages, source.section?.trim()].filter(Boolean).join(", ");
  const passage = source.citation?.trim() ? citationLisible(source.citation) : null;
  const aDesDetails = source.numero_version != null || Boolean(source.nom_fichier);

  return (
    <aside className="sc-panel" aria-label="Détail de la source">
      <header className="sc-panel-head">
        <span className="sc-panel-kicker">
          <StarMark size={12} /> Source officielle
        </span>
        <button type="button" className="sc-icon-btn" onClick={onClose} aria-label="Fermer le détail de la source">
          ×
        </button>
      </header>

      {type && <p className="sc-panel-type">{type}</p>}
      <h2 className="sc-panel-title" dir="auto">
        {sourceTitle(source)}
      </h2>
      {emplacement && <p className="sc-panel-where">{emplacement}</p>}

      {url && (
        <a className="sc-btn sc-btn-line sc-panel-link" href={url} target="_blank" rel="noopener noreferrer">
          Ouvrir sur le site officiel
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" focusable="false">
            <path
              d="M5.5 2.5H2.5v9h9v-3M8 2h4v4M12 2 6.5 7.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="sc-sr-only"> (s&apos;ouvre dans un nouvel onglet)</span>
        </a>
      )}
      {url && <p className="sc-panel-host">{sourceHost(url)}</p>}

      <section className="sc-excerpt" aria-label="Passage utilisé pour la réponse">
        <h3>Ce que dit le document</h3>
        {passage ? (
          <RichText text={passage} />
        ) : (
          <p className="sc-panel-empty">Aucun passage n&apos;a été transmis pour cette source.</p>
        )}
      </section>

      {aDesDetails && (
        <details className="sc-details">
          <summary>Informations sur le document</summary>
          <dl className="sc-meta">
            {source.numero_version != null && (
              <>
                <dt>Version</dt>
                <dd>{source.numero_version}</dd>
              </>
            )}
            {source.nom_fichier && (
              <>
                <dt>Fichier</dt>
                <dd>{source.nom_fichier}</dd>
              </>
            )}
          </dl>
        </details>
      )}
    </aside>
  );
}
