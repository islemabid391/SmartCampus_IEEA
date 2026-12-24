"use client";

import Link from "next/link";
import type { UtilisateurProfil } from "@/src/lib/auth";
import { getLocalTitle, type ConversationItem } from "@/src/lib/conversation";
import { UserAvatar, initialeDe } from "@/src/components/ui/Avatar";

export const RACCOURCIS = [
  { label: "Nos écoles : IIT, ISB, ISA", question: "Pouvez-vous me présenter l'IIT, l'ISB et l'ISA ?" },
  { label: "Formations et diplômes", question: "Quelles formations et quels diplômes proposez-vous ?" },
  { label: "Conditions d'admission", question: "Quelles sont les conditions d'admission ?" },
  { label: "Frais de scolarité", question: "Quels sont les frais de scolarité ?" },
];

type SidebarProps = {
  open: boolean;
  conversations: ConversationItem[];
  activeId: number | null;
  user: UtilisateurProfil | null;
  disabled: boolean;
  onClose: () => void;
  onSelect: (id: number) => void;
  onNew: () => void;
  onShortcut: (question: string) => void;
  onSignIn: () => void;
  onSignUp: () => void;
  onLogout: () => void;
};

function titre(c: ConversationItem): string {
  if (c.titre?.trim()) return c.titre.trim();
  const local = getLocalTitle(c.id);
  if (local) return local;
  if (c.date_creation) {
    const date = new Date(c.date_creation);
    if (!Number.isNaN(date.getTime())) {
      return `Conversation du ${date.toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`;
    }
  }
  return `Conversation ${c.id}`;
}

export function Sidebar({
  open,
  conversations,
  activeId,
  user,
  disabled,
  onClose,
  onSelect,
  onNew,
  onShortcut,
  onSignIn,
  onSignUp,
  onLogout,
}: SidebarProps) {
  return (
    <>
      <div className="sc-scrim" data-open={open} onClick={onClose} aria-hidden="true" />
      <nav className="sc-rail" data-open={open} aria-label="Conversations et compte">
        <button type="button" className="sc-btn sc-btn-primary sc-new" onClick={onNew}>
          Nouvelle conversation
        </button>

        <div className="sc-rail-scroll">
          <h2 className="sc-rail-heading">Raccourcis</h2>
          <ul className="sc-shortcuts">
            {RACCOURCIS.map((r) => (
              <li key={r.label}>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onShortcut(r.question)}
                  title={r.label}
                >
                  {r.label}
                </button>
              </li>
            ))}
          </ul>

          <h2 className="sc-rail-heading">Catalogue</h2>
          <ul className="sc-shortcuts">
            <li>
              <Link href="/formations">Catalogue des formations</Link>
            </li>
            <li>
              <Link href="/tarifs">Frais de scolarité</Link>
            </li>
            <li>
              <Link href="/orientation">Orientation personnalisée</Link>
            </li>
            {/* Démarches candidat : inutiles (et refusées par l'API) pour un compte responsable. */}
            {user?.role !== "responsable" && (
              <>
                <li>
                  <Link href="/preinscription">Préinscription</Link>
                </li>
                <li>
                  <Link href="/rendez-vous">Prendre rendez-vous</Link>
                </li>
              </>
            )}
          </ul>

          {user?.role === "responsable" && (
            <>
              <h2 className="sc-rail-heading">Espace responsable</h2>
              <ul className="sc-shortcuts">
                <li>
                  <Link href="/dashboard/documents">Documents officiels</Link>
                </li>
                <li>
                  <Link href="/dashboard/suivi">Suivi du traitement</Link>
                </li>
                <li>
                  <Link href="/backoffice">Gestion académique</Link>
                </li>
              </ul>
            </>
          )}

          <h2 className="sc-rail-heading">Conversations</h2>
          {conversations.length === 0 ? (
            <p className="sc-rail-empty">Vos conversations apparaîtront ici.</p>
          ) : (
            <ul className="sc-convs">
              {conversations.map((c) => {
                const label = titre(c);
                return (
                  <li key={c.id}>
                    <button
                      type="button"
                      className="sc-conv"
                      aria-current={c.id === activeId ? "true" : undefined}
                      onClick={() => onSelect(c.id)}
                      dir="auto"
                      title={label}
                    >
                      {label}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="sc-account">
          {user ? (
            <>
              <div className="sc-me">
                <UserAvatar initial={initialeDe(user)} />
                <div className="sc-me-info">
                  <p className="sc-me-name">
                    {user.prenom} {user.nom}
                  </p>
                  <p className="sc-me-mail" title={user.email}>
                    {user.email}
                  </p>
                </div>
              </div>
              <button type="button" className="sc-btn sc-btn-quiet" onClick={onLogout}>
                Se déconnecter
              </button>
            </>
          ) : (
            <>
              <div className="sc-me">
                <UserAvatar initial="V" />
                <p className="sc-visitor-note">
                  Vous discutez en tant que visiteur. Avec un compte, vous gardez votre conversation.
                </p>
              </div>
              <div className="sc-actions">
                <button type="button" className="sc-btn sc-btn-line" onClick={onSignIn}>
                  Se connecter
                </button>
                <button type="button" className="sc-btn sc-btn-line" onClick={onSignUp}>
                  Créer un compte
                </button>
              </div>
            </>
          )}
        </div>
      </nav>
    </>
  );
}
