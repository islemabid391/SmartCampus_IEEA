import { ApiError } from "./api";
import { estConnecteAvecCompte } from "./conversation";

export type ActionErreur = "reessayer" | "nouvelle" | "aucune";

export type ErreurAffichee = {
  titre: string;
  detail: string;
  action: ActionErreur;
  /** Requête et code HTTP, pour repérer l'appel qui échoue (affiché dans un bloc repliable). */
  technique?: string;
};

/** Traduit une erreur technique en message compréhensible pour un utilisateur. */
export function expliquerErreur(error: unknown): ErreurAffichee {
  const affichee = traduire(error);
  if (error instanceof ApiError) {
    const requete = error.requete ? `${error.requete} : ` : "";
    return {
      ...affichee,
      technique: `${requete}HTTP ${error.status}${error.message ? ` - ${error.message}` : ""}`,
    };
  }
  return affichee;
}

function traduire(error: unknown): ErreurAffichee {
  if (!(error instanceof ApiError)) {
    return {
      titre: "Une erreur est survenue",
      detail: "La réponse n'a pas pu être obtenue. Réessayez dans un instant.",
      action: "reessayer",
    };
  }

  switch (error.status) {
    case 0:
      return {
        titre: "Serveur injoignable",
        detail: "Vérifiez votre connexion internet, puis réessayez.",
        action: "reessayer",
      };
    case 401:
      if (estConnecteAvecCompte()) {
        return {
          titre: "Session expirée",
          detail:
            "Votre session de compte a expiré ou n'est plus valide. Déconnectez-vous puis reconnectez-vous.",
          action: "aucune",
        };
      }
      return {
        titre: "Session expirée",
        detail:
          "Votre session visiteur a expiré. Commencez une nouvelle conversation ou connectez-vous.",
        action: "nouvelle",
      };
    case 404:
      return {
        titre: "Conversation introuvable",
        detail: "Cette conversation n'existe plus ou a expiré.",
        action: "nouvelle",
      };
    case 429:
      return {
        titre: "Limite de messages atteinte",
        detail: error.message || "Vous avez atteint la limite de messages de cette session.",
        action: "aucune",
      };
    case 502:
    case 503:
    case 504:
      return {
        titre: "Assistant momentanément indisponible",
        detail: "Le service de réponse ne répond pas pour le moment. Réessayez dans un instant.",
        action: "reessayer",
      };
    default:
      return {
        titre: "La demande a échoué",
        detail: error.message || "Réessayez dans un instant.",
        action: "reessayer",
      };
  }
}
