import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { ChatApp } from "@/src/components/chat/ChatApp";
import { json, mockBackend } from "./backend";

const QUESTION = "Quelle différence entre le cycle préparatoire et la licence ?";

function afficherApp() {
  return render(
    <AuthProvider>
      <ChatApp />
    </AuthProvider>
  );
}

async function poserQuestion(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Votre message"), QUESTION);
  await user.click(screen.getByRole("button", { name: "Envoyer" }));
}

const ok = { reponse: { contenu: "Le cycle préparatoire dure deux ans." }, sources: [], source_fiable_trouvee: true };

describe("Reprise automatique quand la conversation n'existe plus côté serveur", () => {
  it("recrée une conversation et renvoie la question une fois sur un 404", async () => {
    let creees = 0;
    const { calls } = mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "POST /sessions": () => json({ token: "vt", date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
      "POST /conversations": () => json({ id: 7 + creees++ }),
      "POST /conversations/7/chat": () => json({ detail: "Conversation introuvable" }, 404),
      "POST /conversations/8/chat": () => json(ok),
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);

    expect(await screen.findByText("Le cycle préparatoire dure deux ans.")).toBeInTheDocument();
    expect(screen.queryByText("Conversation introuvable")).toBeNull();
    expect(calls.filter((c) => c.key === "POST /conversations")).toHaveLength(2);
    expect(within(screen.getByRole("log")).getAllByText(QUESTION)).toHaveLength(1);
  });

  it("repart d'une session propre sur un 401 (session expirée ou inconnue)", async () => {
    window.localStorage.setItem("smartcampus_visitor_token", "ancien-jeton");
    window.localStorage.setItem("smartcampus_active_conversation", "3");
    window.localStorage.setItem("smartcampus_guest_conversations", JSON.stringify([{ id: 3 }]));
    let sessions = 0;
    const { calls } = mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "GET /conversations/3/messages": () => json([]),
      "GET /sessions/me": () => json({ statut: "active" }),
      "POST /conversations/3/chat": () => json({ detail: "Session invalide" }, 401),
      "POST /sessions": () => json({ token: `vt-${++sessions}`, date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
      "POST /conversations": () => json({ id: 9 }),
      "POST /conversations/9/chat": () => json(ok),
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);

    expect(await screen.findByText("Le cycle préparatoire dure deux ans.")).toBeInTheDocument();
    expect(window.localStorage.getItem("smartcampus_visitor_token")).toBe("vt-1");
    expect(calls.some((c) => c.key === "POST /sessions")).toBe(true);
  });

  it("montre les détails techniques repliés quand l'erreur persiste", async () => {
    mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "POST /sessions": () => json({ token: "vt", date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
      "POST /conversations": () => json({ id: 7 }),
      "POST /conversations/7/chat": () => json({ detail: "boom" }, 500),
    });
    const user = userEvent.setup();
    afficherApp();
    await poserQuestion(user);

    expect(await screen.findByText("La demande a échoué")).toBeInTheDocument();
    const details = screen.getByText("Détails techniques").closest("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details).toHaveTextContent("POST /conversations/7/chat : HTTP 500 - boom");
  });

  it("recharge jusqu'à 100 messages de l'historique visiteur", async () => {
    window.localStorage.setItem("smartcampus_visitor_token", "vt");
    window.localStorage.setItem("smartcampus_guest_conversations", JSON.stringify([{ id: 5 }]));
    const { calls } = mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "GET /sessions/me": () => json({ statut: "active" }),
      "GET /conversations/5/messages": () => json([{ id: 1, role: "user", contenu: "Bonjour" }]),
    });
    afficherApp();
    expect(await screen.findByText("Bonjour")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "GET /conversations/5/messages")?.url).toContain("limite=100");
  });
});

describe("Fenêtre de discussion : bulles et avatars", () => {
  const base = {
    "GET /health": () => json({ status: "ok" }),
    "POST /sessions": () => json({ token: "vt", date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
    "POST /conversations": () => json({ id: 7 }),
    "POST /conversations/7/chat": () => json(ok),
  };

  it("accueille avec un message de l'assistant et des réponses rapides cliquables", async () => {
    const { calls } = mockBackend(base);
    const user = userEvent.setup();
    afficherApp();

    expect(await screen.findByText(/Ahlan bik/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Bac informatique" }));
    expect(await screen.findByText("Le cycle préparatoire dure deux ans.")).toBeInTheDocument();
    const envoi = calls.find((c) => c.key === "POST /conversations/7/chat");
    expect(envoi?.body).toContain("J'ai un bac informatique");
  });

  it("place la personne à droite avec l'initiale V, l'assistant à gauche avec l'étoile", async () => {
    mockBackend(base);
    const user = userEvent.setup();
    const { container } = afficherApp();
    await poserQuestion(user);
    await screen.findByText("Le cycle préparatoire dure deux ans.");

    const personne = container.querySelector('.sc-msg[data-role="user"]') as HTMLElement;
    expect(personne.lastElementChild).toHaveClass("sc-avatar-user");
    expect(personne.lastElementChild).toHaveTextContent("V");

    const assistant = container.querySelector('.sc-msg[data-role="assistant"]') as HTMLElement;
    expect(assistant.firstElementChild).toHaveClass("sc-avatar-bot");
    expect(assistant.querySelector(".sc-brand-star")).not.toBeNull();
  });

  it("utilise l'initiale du prénom pour un candidat connecté", async () => {
    window.localStorage.setItem("smartcampus_access_token", "jwt");
    mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "GET /auth/me": () => json({ id: 1, email: "sami@exemple.tn", nom: "Ben", prenom: "Sami" }),
      "GET /me/conversations": () => json([{ id: 7 }]),
      "GET /me/conversations/7/messages": () => json([{ id: 1, role: "user", contenu: "Bonjour" }]),
    });
    const { container } = afficherApp();
    expect(await screen.findByText("Bonjour")).toBeInTheDocument();
    const personne = container.querySelector('.sc-msg[data-role="user"] .sc-avatar-user') as HTMLElement;
    expect(personne).toHaveTextContent("S");
  });

  it("envoie la question d'un raccourci de la colonne latérale", async () => {
    const { calls } = mockBackend(base);
    const user = userEvent.setup();
    afficherApp();
    await user.click(await screen.findByRole("button", { name: "Conditions d'admission" }));
    expect(await screen.findByText("Le cycle préparatoire dure deux ans.")).toBeInTheDocument();
    expect(calls.find((c) => c.key === "POST /conversations/7/chat")?.body).toContain("conditions d'admission");
  });
});
