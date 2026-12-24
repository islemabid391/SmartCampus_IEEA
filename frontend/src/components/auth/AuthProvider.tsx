"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ApiError } from "@/src/lib/api";
import { getAccessToken, getMe, logout as clearAccessToken, SESSION_EXPIREE, type UtilisateurProfil } from "@/src/lib/auth";
import { TEXTES } from "@/src/lib/erreurs";
import { AuthDialog } from "./AuthDialog";
import type { AuthMode, AuthResult } from "./AuthFlow";

type OpenOptions = { mode?: AuthMode; reason?: string };

type AuthContextValue = {
  user: UtilisateurProfil | null;
  ready: boolean;
  /** Augmente à chaque connexion, déconnexion ou association : les écrans rechargent leurs données. */
  authVersion: number;
  flash: string | null;
  dismissFlash: () => void;
  openAuth: (options?: OpenOptions) => void;
  /** Termine une identification faite hors de la fenêtre modale (page /compte). */
  completeAuth: (attached: number) => Promise<void>;
  /**
   * À appeler avant une démarche personnelle (préinscription, équivalence, rendez-vous…).
   * Résout true si le visiteur est (ou devient) identifié, false s'il referme la fenêtre.
   */
  requireAuth: (reason?: string) => Promise<boolean>;
  logoutUser: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth doit être utilisé dans <AuthProvider>.");
  return value;
}

type DialogState = { open: boolean; mode: AuthMode; reason?: string };

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UtilisateurProfil | null>(null);
  const [ready, setReady] = useState(false);
  const [authVersion, setAuthVersion] = useState(0);
  const [flash, setFlash] = useState<string | null>(null);
  const [dialog, setDialog] = useState<DialogState>({ open: false, mode: "signin" });
  const pending = useRef<((ok: boolean) => void) | null>(null);

  const refreshUser = useCallback(async () => {
    if (!getAccessToken()) {
      setUser(null);
      return;
    }
    try {
      setUser(await getMe());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        clearAccessToken();
        setUser(null);
      }
    }
  }, []);

  // Au premier affichage : recharge le profil si un jeton est déjà enregistré dans le navigateur.
  useEffect(() => {
    let annule = false;
    void (async () => {
      await Promise.resolve(); // la lecture du navigateur ne se fait qu'après le premier rendu
      if (getAccessToken()) {
        try {
          const profil = await getMe();
          if (!annule) setUser(profil);
        } catch (error) {
          if (error instanceof ApiError && error.status === 401) clearAccessToken();
        }
      }
      if (!annule) setReady(true);
    })();
    return () => {
      annule = true;
    };
  }, []);

  // Jeton refusé par l'API pendant la navigation : retour en mode visiteur, avec un message clair.
  useEffect(() => {
    const expiree = () => {
      setUser(null);
      setAuthVersion((v) => v + 1);
      setFlash(TEXTES.sessionExpiree);
    };
    window.addEventListener(SESSION_EXPIREE, expiree);
    return () => window.removeEventListener(SESSION_EXPIREE, expiree);
  }, []);

  const openAuth = useCallback((options: OpenOptions = {}) => {
    setDialog({ open: true, mode: options.mode ?? "signin", reason: options.reason });
  }, []);

  const requireAuth = useCallback(
    (reason?: string) => {
      if (getAccessToken()) return Promise.resolve(true);
      return new Promise<boolean>((resolve) => {
        pending.current = resolve;
        openAuth({ mode: "signin", reason });
      });
    },
    [openAuth]
  );

  const closeDialog = useCallback(() => {
    setDialog((current) => ({ ...current, open: false }));
    pending.current?.(false);
    pending.current = null;
  }, []);

  const completeAuth = useCallback(
    async (attached: number) => {
      await refreshUser();
      setAuthVersion((v) => v + 1);
      setFlash(
        attached > 0
          ? "Votre conversation est associée à votre compte. Vous pouvez la poursuivre."
          : "Vous êtes connecté."
      );
    },
    [refreshUser]
  );

  const handleSuccess = useCallback(
    async (result: AuthResult) => {
      const resolve = pending.current; // détaché avant la fermeture : l'événement « close » ne doit pas répondre false
      pending.current = null;
      setDialog((current) => ({ ...current, open: false }));
      await completeAuth(result.attached);
      resolve?.(true);
    },
    [completeAuth]
  );

  const logoutUser = useCallback(() => {
    clearAccessToken();
    setUser(null);
    setAuthVersion((v) => v + 1);
    setFlash("Vous êtes déconnecté.");
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      ready,
      authVersion,
      flash,
      dismissFlash: () => setFlash(null),
      openAuth,
      completeAuth,
      requireAuth,
      logoutUser,
    }),
    [user, ready, authVersion, flash, openAuth, completeAuth, requireAuth, logoutUser]
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
      <AuthDialog
        open={dialog.open}
        mode={dialog.mode}
        reason={dialog.reason}
        onClose={closeDialog}
        onSuccess={handleSuccess}
      />
    </AuthContext.Provider>
  );
}
