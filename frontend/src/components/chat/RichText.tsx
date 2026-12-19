import type { ReactNode } from "react";

/** Rendu minimal et sûr du texte de l'agent : paragraphes, listes, gras, tableaux simples et renvois [1]. */

export type Citations = {
  /** Nombre de sources affichées sous la réponse : [1] à [count] deviennent cliquables. */
  count: number;
  onOpen: (index: number) => void;
};

function inline(text: string, citations?: Citations): ReactNode[] {
  return text.split(/(\*\*[^*\n]+\*\*|\[\d{1,2}\])/g).map((part, i) => {
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    const renvoi = /^\[(\d{1,2})\]$/.exec(part);
    if (renvoi && citations) {
      const n = Number(renvoi[1]);
      if (n >= 1 && n <= citations.count) {
        return (
          <button
            key={i}
            type="button"
            className="sc-cite"
            aria-label={`Ouvrir la source ${n}`}
            onClick={() => citations.onOpen(n - 1)}
          >
            {n}
          </button>
        );
      }
    }
    return part;
  });
}

const LIGNE_TABLEAU = /^\s*\|.*\|?\s*$/;
const SEPARATEUR = /^[\s|:-]+$/;
const PUCE = /^\s*[-*•]\s+/;
const NUMERO = /^\s*\d+[.)]\s+/;
const TITRE = /^\s*#{1,4}\s+/;

function cellules(ligne: string): string[] {
  return ligne
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

function bloc(texte: string, key: number, citations?: Citations): ReactNode {
  const lignes = texte.split("\n").filter((l) => l.trim() !== "");
  if (lignes.length === 0) return null;

  if (lignes.length >= 2 && lignes.every((l) => LIGNE_TABLEAU.test(l))) {
    const lignesDonnees = lignes.filter((l) => !SEPARATEUR.test(l));
    const [entete, ...corps] = lignesDonnees.map(cellules);
    return (
      <div className="sc-table" key={key}>
        <table>
          <thead>
            <tr>
              {entete.map((c, i) => (
                <th key={i} dir="auto">
                  {inline(c, citations)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {corps.map((ligne, r) => (
              <tr key={r}>
                {ligne.map((c, i) => (
                  <td key={i} dir="auto">
                    {inline(c, citations)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (lignes.every((l) => PUCE.test(l))) {
    return (
      <ul key={key}>
        {lignes.map((l, i) => (
          <li key={i} dir="auto">
            {inline(l.replace(PUCE, ""), citations)}
          </li>
        ))}
      </ul>
    );
  }

  if (lignes.every((l) => NUMERO.test(l))) {
    return (
      <ol key={key}>
        {lignes.map((l, i) => (
          <li key={i} dir="auto">
            {inline(l.replace(NUMERO, ""), citations)}
          </li>
        ))}
      </ol>
    );
  }

  return (
    <p key={key} dir="auto">
      {lignes.map((l, i) => (
        <span key={i}>
          {i > 0 && <br />}
          {TITRE.test(l) ? <strong>{inline(l.replace(TITRE, ""), citations)}</strong> : inline(l, citations)}
        </span>
      ))}
    </p>
  );
}

export function RichText({ text, citations }: { text: string; citations?: Citations }) {
  const blocs = text.replace(/\r\n/g, "\n").split(/\n{2,}/);
  return <div className="sc-prose">{blocs.map((b, i) => bloc(b, i, citations))}</div>;
}
