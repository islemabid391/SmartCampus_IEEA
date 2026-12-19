"use client";

import { useEffect, useRef } from "react";
import { AuthFlow, type AuthMode, type AuthResult } from "./AuthFlow";

type AuthDialogProps = {
  open: boolean;
  mode: AuthMode;
  reason?: string;
  onClose: () => void;
  onSuccess: (result: AuthResult) => void;
};

/** Fenêtre modale native : focus piégé, Échap et fond cliquable gérés par le navigateur. */
export function AuthDialog({ open, mode, reason, onClose, onSuccess }: AuthDialogProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="sc-dialog"
      aria-labelledby="sc-auth-title"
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
          <AuthFlow
            key={`${mode}-${reason ?? ""}`}
            initialMode={mode}
            reason={reason}
            onSuccess={onSuccess}
            onCancel={onClose}
          />
        </div>
      )}
    </dialog>
  );
}
