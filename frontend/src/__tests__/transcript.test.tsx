import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Transcript } from "@/src/components/chat/Transcript";
import type { Turn } from "@/src/components/chat/useChat";

const noop = vi.fn();

function afficher(turns: Turn[], user = null) {
  return render(
    <Transcript
      turns={turns}
      booting={false}
      user={user}
      initial="V"
      activeSource={null}
      onSuggest={noop}
      onOpenSource={noop}
      onRetry={noop}
      onNew={noop}
      onAuth={noop}
    />
  );
}

const reponse = (extra: Partial<Turn>): Turn => ({
  id: "a1",
  role: "assistant",
  text: "Réponse de l'assistant.",
  status: "sent",
  ...extra,
});

describe("Transcript : états d'une réponse", () => {
  it("affiche les sources officielles et marque la réponse comme sourcée", () => {
    const { container } = afficher([
      reponse({ sources: [{ titre_document: "Brochure IIT", page_debut: 3, page_fin: 4 }], sourceFiable: true }),
    ]);
    expect(screen.getByRole("button", { name: "Brochure IIT, pages 3 à 4" })).toBeInTheDocument();
    expect(container.querySelector('[data-state="sourced"]')).not.toBeNull();
  });

  it("signale clairement l'absence de source officielle", () => {
    const { container } = afficher([reponse({ sources: [], sourceFiable: false })]);
    expect(screen.getByText(/Aucune source officielle n'a été trouvée/)).toBeInTheDocument();
    expect(container.querySelector('[data-state="unsourced"]')).not.toBeNull();
  });

  it("n'affirme rien sur les sources d'un message de l'historique", () => {
    const { container } = afficher([reponse({})]);
    expect(screen.queryByText(/Aucune source officielle/)).toBeNull();
    expect(container.querySelector('[data-state="plain"]')).not.toBeNull();
  });

  it("met en évidence une demande de précision", () => {
    const { container } = afficher([reponse({ text: "De quelle formation parlez-vous ?", precision: true })]);
    expect(screen.getByText(/a besoin d'une précision/)).toBeInTheDocument();
    expect(container.querySelector('[data-state="precision"]')).not.toBeNull();
  });

  it("affiche le chargement avec un état occupé", () => {
    const { container } = afficher([reponse({ status: "pending", text: "" })]);
    expect(screen.getByText(/Consultation des documents officiels/)).toBeInTheDocument();
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
  });

  it("affiche une erreur distincte avec un bouton Réessayer", () => {
    afficher([
      reponse({
        status: "error",
        text: "",
        erreur: { titre: "Serveur injoignable", detail: "Vérifiez votre connexion.", action: "reessayer" },
      }),
    ]);
    expect(screen.getByRole("alert")).toHaveTextContent("Serveur injoignable");
    expect(screen.getByRole("button", { name: "Réessayer" })).toBeInTheDocument();
  });

  it("propose la création de compte pour une démarche, seulement aux visiteurs", () => {
    const turn = reponse({ demarche: true });
    const { unmount } = afficher([turn]);
    expect(screen.getByRole("button", { name: "Créer un compte" })).toBeInTheDocument();
    unmount();
    afficher([turn], { id: 1, email: "a@b.tn", nom: "N", prenom: "P" } as never);
    expect(screen.queryByRole("button", { name: "Créer un compte" })).toBeNull();
  });

  it("rend les listes et les tableaux du texte de l'agent", () => {
    afficher([reponse({ text: "Voici :\n\n- Prépa\n- Licence\n\n| Cycle | Durée |\n|---|---|\n| Prépa | 2 ans |" })]);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("columnheader", { name: "Durée" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "2 ans" })).toBeInTheDocument();
  });
});
