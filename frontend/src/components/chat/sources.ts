import type { SourceItem } from "@/src/lib/conversation";

const TYPES: Record<string, string> = {
  brochure: "Brochure",
  faq: "Questions fréquentes",
  reglement: "Règlement",
  tarifs: "Tarifs",
  autre: "Document officiel",
};

/** Retire les étiquettes techniques d'un titre, ex. « [TEST SA-46] » ou l'extension du fichier. */
export function titrePropre(titre: string): string {
  return titre
    .replace(/^\s*\[[^\]]{1,40}\]\s*/, "")
    .replace(/\.(txt|pdf|docx?)$/i, "")
    .trim();
}

export function sourceTitle(source: SourceItem): string {
  const brut = source.titre_document?.trim() || source.nom_fichier?.trim() || "";
  return titrePropre(brut) || "Document officiel";
}

export function sourceType(source: SourceItem): string | null {
  if (!source.type_document) return null;
  return TYPES[source.type_document] ?? null;
}

export function sourcePages(source: SourceItem): string | null {
  const { page_debut: debut, page_fin: fin } = source;
  if (debut == null) return null;
  return fin != null && fin !== debut ? `pages ${debut} à ${fin}` : `page ${debut}`;
}

/** Libellé court d'une pastille : titre et page. */
export function sourceChipLabel(source: SourceItem): string {
  const pages = sourcePages(source);
  return pages ? `${sourceTitle(source)}, ${pages}` : sourceTitle(source);
}

/** Adresse officielle, seulement si c'est un lien web (jamais javascript: ou autre schéma). */
export function sourceUrl(source: SourceItem): string | null {
  const url = source.url_officielle?.trim();
  return url && /^https?:\/\//i.test(url) ? url : null;
}

export function sourceHost(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/**
 * Rend un passage extrait d'un PDF ou d'un fichier texte lisible : les retours à la ligne de mise
 * en page deviennent des espaces, les mots coupés en fin de ligne sont recollés ; les listes et
 * tableaux sont conservés.
 */
export function citationLisible(citation: string): string {
  const texte = citation.replace(/\r\n/g, "\n").replace(/([\p{L}])-\n([\p{L}])/gu, "$1$2").trim();
  return texte
    .split(/\n{2,}/)
    .map((paragraphe) => {
      const lignes = paragraphe.split("\n");
      const structure = lignes.some((l) => /^\s*([-*•]|\d+[.)])\s+/.test(l) || /^\s*\|/.test(l));
      return structure ? paragraphe : lignes.map((l) => l.trim()).join(" ").replace(/\s{2,}/g, " ");
    })
    .join("\n\n");
}

/**
 * Retire du texte de la réponse les références techniques qui ne parlent pas à un candidat
 * (nom de fichier, numéro de version, étiquette de test). Mesure de protection : la correction
 * durable consiste à ne plus les transmettre au modèle (voir la numérotation des sources).
 */
export function nettoyerTexteReponse(texte: string): string {
  return texte
    .replace(/\s*\((?:[^()]*\.(?:txt|pdf|docx?)[^()]*)\)/gi, "")
    .replace(/\[TEST[^\]]*\]\s*/g, "")
    .replace(/[ \t]{2,}/g, " ");
}
