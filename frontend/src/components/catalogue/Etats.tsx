"use client";

export function Chargement({ texte }: { texte: string }) {
  return (
    <p className="sc-cat-state" role="status">
      {texte}
    </p>
  );
}

export function Erreur({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="sc-banner sc-banner-error" role="alert">
      <p>Impossible de charger les informations. {message}</p>
      <button type="button" className="sc-btn sc-btn-line" onClick={onRetry}>
        Réessayer
      </button>
    </div>
  );
}
