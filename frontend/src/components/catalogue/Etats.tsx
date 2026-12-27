"use client";

export function Chargement({ texte }: { texte: string }) {
  return (
    <p className="sc-cat-state" role="status">
      {texte}
    </p>
  );
}

/** Échec de chargement : même encadré que les erreurs de l'assistant (titre, explication, bouton Réessayer). */
export function Erreur({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="sc-notice sc-notice-error" role="alert">
      <p className="sc-notice-title">Impossible de charger les informations</p>
      <p>{message}</p>
      <div className="sc-actions">
        <button type="button" className="sc-btn sc-btn-line" onClick={onRetry}>
          Réessayer
        </button>
      </div>
    </div>
  );
}
