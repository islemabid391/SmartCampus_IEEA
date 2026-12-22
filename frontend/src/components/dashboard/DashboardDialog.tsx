"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

type Props = {
  open: boolean;
  titre: string;
  onClose: () => void;
  large?: boolean;
  children: ReactNode;
};

/** Fenêtre modale native (même mécanique que la fenêtre de connexion) : Échap et fond cliquable gérés par le navigateur. */
export function DashboardDialog({ open, titre, onClose, large, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const titreId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={`sc-dialog${large ? " sc-dash-dialog-large" : ""}`}
      aria-labelledby={titreId}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === ref.current) onClose();
      }}
    >
      {open && (
        <div className="sc-dialog-body">
          <button type="button" className="sc-dialog-close" aria-label="Fermer" onClick={onClose}>
            ×
          </button>
          <h2 id={titreId} className="sc-auth-title">
            {titre}
          </h2>
          {children}
        </div>
      )}
    </dialog>
  );
}
