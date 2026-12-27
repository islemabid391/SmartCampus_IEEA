import { ApiError } from "./api";
import { estConnecteAvecCompte } from "./conversation";

/**
 * Traduction unique des erreurs de l'application.
 *
 * Toutes les pages (assistant, catalogue, préinscription, rendez-vous, espace responsable,
 * back-office) passent par ce module : le même problème donne le même titre et le même texte,
 * quel que soit l'écran.
 */

export type ActionErreur = "reessayer" | "nouvelle" | "connexion" | "aucune";

export type ErreurAffichee = {
  titre: string;
  detail: string;
  action: ActionErreur;
  /** Requête et code HTTP, pour repérer l'appel qui échoue (affiché dans un bloc repliable). */
  technique?: string;
};

/**
 * « chat » : conversation avec l'assistant (session visiteur, conversation, service d'IA).
 * « compte » : écran réservé à un utilisateur connecté (candidat ou responsable).
 * « public » : écran consultable sans compte (catalogue, tarifs, orientation).
 */
export type ContexteErreur = "chat" | "compte" | "public";

/** Textes communs, réutilisés par les écrans qui affichent leur propre état. */
export const TEXTES = {
  injoignable: "Le serveur ne répond pas. Vérifiez votre connexion, puis réessayez.",
  sessionExpiree: "Votre session a expiré. Reconnectez-vous pour continuer.",
  connexionRequise: "Connectez-vous pour continuer.",
  accesRefuse: "Votre compte n'a pas l'autorisation d'effectuer cette action.",
  iaIndisponible: "Le service de réponse ne répond pas pour le moment. Réessayez dans un instant.",
  serveurEnErreur: "Une erreur interne est survenue côté serveur. Réessayez dans un instant.",
  inconnue: "Une erreur inattendue est survenue. Réessayez dans un instant.",
} as const;

/** Messages techniques renvoyés par FastAPI ou par le navigateur, jamais montrés tels quels. */
const MESSAGES_TECHNIQUES =
  /^(erreur http \d+|internal server error|not found|forbidden|unauthorized|failed to fetch|networkerror|load failed)/i;

function messageServeur(error: ApiError): string | null {
  const m = error.message?.trim();
  return m && !MESSAGES_TECHNIQUES.test(m) ? m : null;
}

/** Traduit une erreur technique en titre, explication et action proposée. */
export function expliquerErreur(error: unknown, contexte: ContexteErreur = "chat"): ErreurAffichee {
  const affichee = traduire(error, contexte);
  if (error instanceof ApiError) {
    const requete = error.requete ? `${error.requete} : ` : "";
    return {
      ...affichee,
      technique: `${requete}HTTP ${error.status}${error.message ? ` - ${error.message}` : ""}`,
    };
  }
  return affichee;
}

/** Une phrase prête à afficher dans un bandeau (enregistrement, suppression, réservation…). */
export function messageErreur(error: unknown, contexte: ContexteErreur = "compte"): string {
  return expliquerErreur(error, contexte).detail;
}

function traduire(error: unknown, contexte: ContexteErreur): ErreurAffichee {
  if (!(error instanceof ApiError)) {
    // Erreur levée par l'interface elle-même (contrôle de formulaire) : son texte est déjà lisible.
    const texte =
      error instanceof Error && error.message && !MESSAGES_TECHNIQUES.test(error.message)
        ? error.message
        : null;
    return {
      titre: "Une erreur est survenue",
      detail:
        texte ??
        (contexte === "chat"
          ? "La réponse n'a pas pu être obtenue. Réessayez dans un instant."
          : TEXTES.inconnue),
      action: "reessayer",
    };
  }

  const serveur = messageServeur(error);

  switch (error.status) {
    case 0:
      return { titre: "Serveur injoignable", detail: TEXTES.injoignable, action: "reessayer" };

    case 401:
      if (contexte === "chat") {
        return {
          titre: "Session expirée",
          detail: "Votre session visiteur a expiré. Commencez une nouvelle conversation ou connectez-vous.",
          action: "nouvelle",
        };
      }
      if (estConnecteAvecCompte()) {
        return {
          titre: "Session expirée",
          detail:
            "Votre session de compte a expiré ou n'est plus valide. Déconnectez-vous puis reconnectez-vous.",
          action: "aucune",
        };
      }
      return {
        titre: error.message === "Connexion requise." ? "Connexion requise" : "Session expirée",
        detail: error.message === "Connexion requise." ? TEXTES.connexionRequise : TEXTES.sessionExpiree,
        action: "connexion",
      };

    case 403:
      return { titre: "Accès refusé", detail: serveur ?? TEXTES.accesRefuse, action: "aucune" };

    case 404:
      if (contexte === "chat") {
        return {
          titre: "Conversation introuvable",
          detail: "Cette conversation n'existe plus ou a expiré.",
          action: "nouvelle",
        };
      }
      return { titre: "Introuvable", detail: serveur ?? "L'élément demandé n'existe plus.", action: "reessayer" };

    case 400:
    case 409:
    case 422:
      return {
        titre: error.status === 409 ? "Action impossible" : "Informations à corriger",
        detail: serveur ?? "Vérifiez les informations saisies, puis réessayez.",
        action: "aucune",
      };

    case 413:
      return { titre: "Fichier trop volumineux", detail: serveur ?? "Choisissez un fichier plus léger.", action: "aucune" };

    case 429:
      return {
        titre: "Limite de messages atteinte",
        detail: serveur ?? "Vous avez atteint la limite de messages de cette session.",
        action: "aucune",
      };

    case 502:
    case 503:
    case 504:
      return {
        titre: contexte === "chat" ? "Assistant momentanément indisponible" : "Service momentanément indisponible",
        detail: TEXTES.iaIndisponible,
        action: "reessayer",
      };

    default:
      return {
        titre: "La demande a échoué",
        detail: serveur ?? (error.status >= 500 ? TEXTES.serveurEnErreur : "Réessayez dans un instant."),
        action: "reessayer",
      };
  }
}
