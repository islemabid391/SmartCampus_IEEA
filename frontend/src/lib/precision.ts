import type { ChatReplyPayload, SourceItem } from "./conversation";

const QUESTION_FINALE = /\?\s*["»”)*_]*\s*$/;
const FORMULE_PRECISION =
  /(pouvez|pourriez)[- ]vous\s+(me\s+)?pr[ée]ciser|de quelle (formation|fili[èe]re|sp[ée]cialit[ée]|[ée]cole)/i;

/**
 * Détecte une demande de précision de l'agent. Utilise le champ du Backend s'il existe ;
 * sinon une réponse SANS source qui se termine par une question est traitée comme une
 * demande de précision. (Adaptez cette fonction si le Backend expose un indicateur explicite.)
 */
export function detecterPrecision(
  payload: ChatReplyPayload,
  texte: string,
  sources: SourceItem[]
): boolean {
  if (typeof payload.demande_precision === "boolean") return payload.demande_precision;
  if (sources.length > 0) return false;
  return QUESTION_FINALE.test(texte.trim()) || FORMULE_PRECISION.test(texte);
}

const DEMARCHE =
  /pr[ée][- ]?inscri|inscri(re|ption)|tasjil|ta[sc]j[iy]l|[ée]quivalence|rendez[- ]?vous|\brdv\b|entretien|dossier de candidature|معادلة|تسجيل|موعد/i;

/** Vrai si la question du visiteur parle d'une démarche qui demandera un compte. */
export function detecterDemarche(question: string): boolean {
  return DEMARCHE.test(question);
}
