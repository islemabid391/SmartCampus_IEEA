import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider, useAuth } from "@/src/components/auth/AuthProvider";
import { ChatApp } from "@/src/components/chat/ChatApp";
import { json, mockBackend } from "./backend";

const visiteur = () => {
  window.localStorage.setItem("smartcampus_visitor_token", "vt-1");
  window.localStorage.setItem("smartcampus_guest_conversations", JSON.stringify([{ id: 7, titre: "Ma question" }]));
};

const routes = {
  "GET /health": () => json({ status: "ok" }),
  "GET /sessions/me": () => json({ statut: "active" }),
  "GET /conversations/7/messages": () => json([]),
  "POST /auth/login": () => json({ access_token: "jwt-1", token_type: "bearer", expires_in: 3600 }),
  "POST /auth/register": () => json({ access_token: "jwt-1", token_type: "bearer", expires_in: 3600 }),
  "GET /auth/me": () => json({ id: 1, email: "sami@exemple.tn", nom: "Ben", prenom: "Sami" }),
  "GET /sessions/me/rattachement": () => json({ rattachable: true, nb_conversations: 1, nb_messages: 2 }),
  "POST /sessions/me/rattachement": () => json({ conversations_rattachees: 1 }),
  "GET /me/conversations": () => json([{ id: 7, titre: "Ma question" }]),
  "GET /me/conversations/7/messages": () =>
    json([
      { id: 1, role: "user", contenu: "Ma question" },
      { id: 2, role: "assistant", contenu: "Ma réponse conservée" },
    ]),
};

function afficherApp() {
  return render(
    <AuthProvider>
      <ChatApp />
    </AuthProvider>
  );
}

async function seConnecter(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Se connecter" }));
  const fenetre = await screen.findByRole("dialog");
  await user.type(within(fenetre).getByLabelText("Adresse email"), "sami@exemple.tn");
  await user.type(within(fenetre).getByLabelText("Mot de passe"), "motdepasse1");
  await user.click(within(fenetre).getByRole("button", { name: "Se connecter" }));
}

describe("SA-84 : connexion progressive et association de la conversation", () => {
  it("ne rattache la conversation qu'après un accord explicite, puis la reprend", async () => {
    visiteur();
    const { calls } = mockBackend(routes);
    const user = userEvent.setup();
    afficherApp();
    await seConnecter(user);

    expect(await screen.findByText("Garder votre conversation ?")).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /sessions/me/rattachement")).toBe(false);

    const bouton = screen.getByRole("button", { name: "Associer ma conversation" });
    expect(bouton).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(bouton);

    expect(await screen.findByText(/Votre conversation est associée à votre compte/)).toBeInTheDocument();
    const envoi = calls.find((c) => c.key === "POST /sessions/me/rattachement");
    expect(envoi?.body).toContain('"consentement":true');
    expect(await screen.findByText("Ma réponse conservée")).toBeInTheDocument();
    expect(screen.getByText("Sami Ben")).toBeInTheDocument();
    expect(window.localStorage.getItem("smartcampus_visitor_token")).toBeNull();
  });

  it("permet de continuer sans associer : aucun rattachement n'est envoyé", async () => {
    visiteur();
    const { calls } = mockBackend(routes);
    const user = userEvent.setup();
    afficherApp();
    await seConnecter(user);

    await user.click(await screen.findByRole("button", { name: "Continuer sans l'associer" }));
    expect(await screen.findByText("Vous êtes connecté.")).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /sessions/me/rattachement")).toBe(false);
  });

  it("n'envoie pas d'inscription tant que le consentement n'est pas donné", async () => {
    const { calls } = mockBackend({ ...routes, "GET /conversations/7/messages": () => json([]) });
    const user = userEvent.setup();
    afficherApp();

    await user.click(await screen.findByRole("button", { name: "Créer un compte" }));
    const fenetre = await screen.findByRole("dialog");
    const consentement = within(fenetre).getByRole("checkbox");
    expect(consentement).not.toBeChecked();

    await user.type(within(fenetre).getByLabelText("Prénom"), "Sami");
    await user.type(within(fenetre).getByLabelText("Nom"), "Ben");
    await user.type(within(fenetre).getByLabelText("Adresse email"), "sami@exemple.tn");
    await user.type(within(fenetre).getByLabelText("Mot de passe"), "motdepasse1");
    await user.click(within(fenetre).getByRole("button", { name: "Créer mon compte" }));

    expect(await within(fenetre).findByRole("alert")).toHaveTextContent(/Acceptez le traitement/);
    expect(calls.some((c) => c.key === "POST /auth/register")).toBe(false);
  });

  it("propose de s'identifier quand la question concerne une démarche", async () => {
    mockBackend({
      ...routes,
      "POST /sessions": () => json({ token: "vt-2", date_expiration: "2030-01-01", expire_dans_secondes: 3600 }),
      "POST /conversations": () => json({ id: 7 }),
      "POST /conversations/7/chat": () =>
        json({ reponse: { contenu: "Voici la marche à suivre." }, sources: [], source_fiable_trouvee: false }),
    });
    window.localStorage.clear();
    const user = userEvent.setup();
    afficherApp();

    await user.click(await screen.findByRole("button", { name: "Demande d'équivalence" }));
    expect(await screen.findByText(/Cette démarche nécessite un compte/)).toBeInTheDocument();

    const invite = screen.getByText(/Cette démarche nécessite un compte/).closest(".sc-invite") as HTMLElement;
    await user.click(within(invite).getByRole("button", { name: "Créer un compte" }));
    const fenetre = await screen.findByRole("dialog");
    expect(within(fenetre).getByRole("heading", { name: "Créer un compte" })).toBeInTheDocument();
    expect(fenetre).toHaveTextContent("Pour poursuivre votre démarche");
  });

  it("requireAuth() répond false si le visiteur ferme la fenêtre", async () => {
    mockBackend(routes);
    let resultat: boolean | null = null;
    function Declencheur() {
      const { requireAuth } = useAuth();
      return (
        <button onClick={async () => { resultat = await requireAuth("Pour votre préinscription"); }}>
          Lancer la préinscription
        </button>
      );
    }
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <Declencheur />
      </AuthProvider>
    );
    await user.click(screen.getByRole("button", { name: "Lancer la préinscription" }));
    const fenetre = await screen.findByRole("dialog");
    expect(fenetre).toHaveTextContent("Pour votre préinscription");
    await user.click(within(fenetre).getByRole("button", { name: "Fermer" }));
    await new Promise((r) => setTimeout(r, 20));
    expect(resultat).toBe(false);
  });
});
