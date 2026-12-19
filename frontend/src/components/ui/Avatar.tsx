import { StarMark } from "./StarMark";

/** Avatar de l'assistant : l'étoile de la marque. */
export function BotAvatar({ large = false }: { large?: boolean }) {
  return (
    <span className={`sc-avatar sc-avatar-bot${large ? " sc-avatar-lg" : ""}`} aria-hidden="true">
      <StarMark size={large ? 22 : 17} className="sc-brand-star" />
    </span>
  );
}

/** Avatar de la personne : la première lettre de son nom (V pour un visiteur). */
export function UserAvatar({ initial }: { initial: string }) {
  return (
    <span className="sc-avatar sc-avatar-user" aria-hidden="true">
      {initial}
    </span>
  );
}

export function initialeDe(user: { prenom?: string; nom?: string; email?: string } | null): string {
  if (!user) return "V";
  const source = user.prenom?.trim() || user.nom?.trim() || user.email?.trim() || "?";
  return source[0].toUpperCase();
}
