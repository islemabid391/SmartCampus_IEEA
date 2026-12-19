import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { ChatApp } from "@/src/components/chat/ChatApp";
import { json, mockBackend } from "./backend";

const QUESTION = "Quelle est la durée du cycle préparatoire ?";

const base = {
  "GET /health": () => json({ status: "ok" }),
  "POST /sessions": () => json({ token: "vt-1", date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
  "GET /sessions/me": () => json({ statut: "active" }),
  "POST /conversations": () => json({ id: 7, titre: null }),
};

function afficherApp() {
  return render(
    <AuthProvider>
      <ChatApp />
    </AuthProvider>
  );
}

async function poserQuestion(user: ReturnType<typeof userEvent.setup>) {
  const champ = await screen.findByLabelText("Votre message");
  await user.type(champ, QUESTION);
  await user.click(screen.getByRole("button", { name: "Envoyer" }));
}

describe("SA-83 : chat du visiteur", () => {
  it("envoie un message, affiche la réponse et ouvre le détail d'une source", async () => {
    mockBackend({
      ...base,
      "POST /conversations/7/chat": () =>
        json({
          reponse: { contenu: "Le cycle préparatoire dure deux ans." },
          sources: [{ titre_document: "Brochure IIT", page_debut: 3, citation: "Le cycle dure deux ans." }],
          source_fiable_trouvee: true,
        }),
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);

    expect(await screen.findByText("Le cycle préparatoire dure deux ans.")).toBeInTheDocument();
    const puce = screen.getByRole("button", { name: "Brochure IIT, page 3" });
    await user.click(puce);
    expect(await screen.findByRole("complementary", { name: "Détail de la source" })).toHaveTextContent(
      "Le cycle dure deux ans."
    );
  });

  it("affiche une erreur à part, puis réessaie sans dupliquer la question", async () => {
    let appels = 0;
    mockBackend({
      ...base,
      "POST /conversations/7/chat": () => {
        appels += 1;
        return appels === 1
          ? json({ detail: "indisponible" }, 503)
          : json({ reponse: { contenu: "Deux ans." }, sources: [], source_fiable_trouvee: false });
      },
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);

    expect(await screen.findByText("Assistant momentanément indisponible")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Réessayer" }));

    expect(await screen.findByText("Deux ans.")).toBeInTheDocument();
    expect(within(screen.getByRole("log")).getAllByText(QUESTION)).toHaveLength(1);
    expect(screen.queryByText("Assistant momentanément indisponible")).toBeNull();
  });

  it("indique que le serveur est injoignable et bloque l'envoi", async () => {
    mockBackend({ "GET /health": () => json({ detail: "down" }, 503) });
    afficherApp();
    expect(await screen.findByText(/Le serveur ne répond pas/)).toBeInTheDocument();
    expect(await screen.findByLabelText("Votre message")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Envoyer" })).toBeDisabled();
  });

  it("ne traite pas une réponse sans source comme une demande de précision quand elle n'en pose pas", async () => {
    mockBackend({
      ...base,
      "POST /conversations/7/chat": () =>
        json({ reponse: { contenu: "Je n'ai pas cette information." }, sources: [], source_fiable_trouvee: false }),
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);
    expect(await screen.findByText(/Aucune source officielle n'a été trouvée/)).toBeInTheDocument();
    expect(screen.queryByText(/a besoin d'une précision/)).toBeNull();
  });
});
