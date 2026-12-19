import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SourcePanel } from "@/src/components/chat/SourcePanel";
import { Transcript } from "@/src/components/chat/Transcript";
import { citationLisible, nettoyerTexteReponse, titrePropre } from "@/src/components/chat/sources";
import type { Turn } from "@/src/components/chat/useChat";

function afficher(turn: Turn, onOpenSource = vi.fn()) {
  render(
    <Transcript
      turns={[turn]}
      booting={false}
      user={null}
      initial="V"
      activeSource={null}
      onSuggest={vi.fn()}
      onOpenSource={onOpenSource}
      onRetry={vi.fn()}
      onNew={vi.fn()}
      onAuth={vi.fn()}
    />
  );
  return onOpenSource;
}

const reponse = (extra: Partial<Turn>): Turn => ({
  id: "a1",
  role: "assistant",
  text: "Les frais sont de 6500 TND.",
  status: "sent",
  ...extra,
});

describe("Affichage des sources", () => {
  it("retire les étiquettes techniques du titre", () => {
    expect(titrePropre("[TEST SA-46] Frais de scolarité")).toBe("Frais de scolarité");
    expect(titrePropre("frais.txt")).toBe("frais");
    afficher(reponse({ sources: [{ titre_document: "[TEST SA-46] Frais de scolarité" }], sourceFiable: true }));
    expect(screen.getByRole("button", { name: "Frais de scolarité" })).toBeInTheDocument();
    expect(screen.queryByText(/TEST SA-46/)).toBeNull();
  });

  it("n'affiche aucune source quand le Backend n'en reconnaît aucune de fiable", () => {
    afficher(reponse({ sources: [{ titre_document: "Master MPC" }], sourceFiable: false }));
    expect(screen.queryByRole("button", { name: /Master MPC/ })).toBeNull();
    expect(screen.getByText(/Aucune source officielle n'a été trouvée/)).toBeInTheDocument();
  });

  it("transforme [1] en renvoi cliquable vers la source, et ignore les numéros inconnus", async () => {
    const ouvrir = afficher(
      reponse({
        text: "Les frais sont de 6500 TND [1]. Autre remarque [7].",
        sources: [{ titre_document: "Frais de scolarité" }],
        sourceFiable: true,
      })
    );
    await userEvent.click(screen.getByRole("button", { name: "Ouvrir la source 1" }));
    expect(ouvrir).toHaveBeenCalledWith("a1", 0);
    expect(screen.queryByRole("button", { name: "Ouvrir la source 7" })).toBeNull();
    expect(screen.getByText(/\[7\]/)).toBeInTheDocument();
  });

  it("masque les références techniques que le modèle recopie dans sa réponse", () => {
    expect(
      nettoyerTexteReponse("Indiqué dans le document [TEST SA-46] Frais de scolarité (frais.txt, version 1).")
    ).toBe("Indiqué dans le document Frais de scolarité.");
    afficher(reponse({ text: "Voir [TEST SA-46] Frais de scolarité (frais.txt, version 1)." }));
    expect(screen.queryByText(/frais\.txt/)).toBeNull();
  });
});

describe("Panneau de la source", () => {
  const source = {
    titre_document: "[TEST SA-46] Frais de scolarité",
    type_document: "tarifs",
    nom_fichier: "frais.txt",
    numero_version: 1,
    page_debut: 2,
    citation: "Les frais de scolarité du cycle\ningénieur sont de\n6500 TND par an.",
  };

  it("présente le document comme une page lisible, avec un lien vers le site officiel", () => {
    render(<SourcePanel source={{ ...source, url_officielle: "https://iit.tn/admission/" }} onClose={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Frais de scolarité" })).toBeInTheDocument();
    const lien = screen.getByRole("link", { name: /Ouvrir sur le site officiel/ });
    expect(lien).toHaveAttribute("href", "https://iit.tn/admission/");
    expect(lien).toHaveAttribute("target", "_blank");
    expect(lien).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.getByText("iit.tn")).toBeInTheDocument();
    // le passage est un paragraphe continu, pas des lignes coupées
    expect(screen.getByText("Les frais de scolarité du cycle ingénieur sont de 6500 TND par an.")).toBeInTheDocument();
  });

  it("n'affiche aucun lien sans adresse, ni pour un schéma dangereux", () => {
    const { rerender } = render(<SourcePanel source={source} onClose={vi.fn()} />);
    expect(screen.queryByRole("link")).toBeNull();
    rerender(<SourcePanel source={{ ...source, url_officielle: "javascript:alert(1)" }} onClose={vi.fn()} />);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("range les informations techniques dans un bloc repliable", () => {
    render(<SourcePanel source={source} onClose={vi.fn()} />);
    const details = screen.getByText("Informations sur le document").closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
  });

  it("recolle les lignes coupées et les mots césurés", () => {
    expect(citationLisible("L'admis-\nsion se fait\nsur dossier.\n\n- Bac\n- Entretien")).toBe(
      "L'admission se fait sur dossier.\n\n- Bac\n- Entretien"
    );
  });
});
