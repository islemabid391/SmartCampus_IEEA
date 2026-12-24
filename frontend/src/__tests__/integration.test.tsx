import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import BackofficePage from "@/app/backoffice/page";
import { AuthProvider, useAuth } from "@/src/components/auth/AuthProvider";
import { CandidatGuard } from "@/src/components/auth/CandidatGuard";
import { ChatApp } from "@/src/components/chat/ChatApp";
import { Sidebar } from "@/src/components/chat/Sidebar";
import { ApiError } from "@/src/lib/api";
import { authFetch } from "@/src/lib/auth";
import { createTarif, listTarifs } from "@/src/lib/backoffice";
import { expliquerErreur, messageErreur, TEXTES } from "@/src/lib/erreurs";
import { STORAGE_KEYS } from "@/src/lib/storage";
import { json, mockBackend } from "./backend";
import { routeur } from "./setup";

const candidat = { id: 1, email: "amal@exemple.tn", nom: "Ben Salah", prenom: "Amal", role: "candidat" };
const responsable = { id: 2, email: "resp@iit.tn", nom: "Trabelsi", prenom: "Sonia", role: "responsable" };
const connecte = () => window.localStorage.setItem(STORAGE_KEYS.accessToken, "jwt-test");

// ------------------------------------------------------------------ erreurs

describe("Erreurs : une seule traduction pour toute l'application", () => {
  it("traduit les cas réseau, session, droits et validation", () => {
    expect(messageErreur(new ApiError(0, "Le serveur ne répond pas."))).toBe(TEXTES.injoignable);
    expect(messageErreur(new ApiError(401, "Token invalide"))).toBe(TEXTES.sessionExpiree);
    expect(messageErreur(new ApiError(401, "Connexion requise."))).toBe(TEXTES.connexionRequise);
    expect(messageErreur(new ApiError(403, "Forbidden"))).toBe(TEXTES.accesRefuse);
    expect(messageErreur(new ApiError(403, "Un compte candidat actif est nécessaire."))).toBe(
      "Un compte candidat actif est nécessaire."
    );
    expect(messageErreur(new ApiError(409, "Ce créneau vient d'être réservé."))).toBe("Ce créneau vient d'être réservé.");
    expect(messageErreur(new ApiError(500, "Internal Server Error"))).toBe(TEXTES.serveurEnErreur);
    expect(messageErreur(new ApiError(500, "Erreur HTTP 500"))).toBe(TEXTES.serveurEnErreur);
    expect(messageErreur(new Error("Choisissez un fichier."))).toBe("Choisissez un fichier.");
    expect(messageErreur(new TypeError("Failed to fetch"))).toBe(TEXTES.inconnue);
  });

  it("présente pareil une indisponibilité du service d'IA, avec un titre adapté à l'écran", () => {
    const chat = expliquerErreur(new ApiError(503, "LLM indisponible", "POST /conversations/7/chat"), "chat");
    const ecran = expliquerErreur(new ApiError(504, "timeout"), "compte");
    expect(chat.titre).toBe("Assistant momentanément indisponible");
    expect(ecran.titre).toBe("Service momentanément indisponible");
    expect(chat.detail).toBe(TEXTES.iaIndisponible);
    expect(ecran.detail).toBe(TEXTES.iaIndisponible);
    expect(chat.action).toBe("reessayer");
    expect(chat.technique).toBe("POST /conversations/7/chat : HTTP 503 - LLM indisponible");
  });

  it("garde le vocabulaire de l'assistant pour la session visiteur", () => {
    expect(expliquerErreur(new ApiError(401, "x"), "chat").action).toBe("nouvelle");
    expect(expliquerErreur(new ApiError(401, "x"), "compte").action).toBe("connexion");
    expect(expliquerErreur(new ApiError(404, "x"), "chat").titre).toBe("Conversation introuvable");
  });
});

// ------------------------------------------------------------------ connexion

function Etat() {
  const { user, ready, flash } = useAuth();
  return (
    <p>
      {ready ? (user ? `connecté:${user.prenom}` : "visiteur") : "…"} | {flash}
    </p>
  );
}

describe("Session expirée", () => {
  it("un jeton refusé par l'API remet l'interface en mode visiteur avec un message clair", async () => {
    connecte();
    let refuse = false;
    mockBackend({
      "GET /auth/me": () => json(candidat),
      "GET /me/preinscriptions": () => (refuse ? json({ detail: "Token expiré" }, 401) : json([])),
    });
    render(
      <AuthProvider>
        <Etat />
      </AuthProvider>
    );
    expect(await screen.findByText(/connecté:Amal/)).toBeInTheDocument();

    refuse = true;
    await expect(authFetch("/me/preinscriptions")).rejects.toMatchObject({ status: 401 });

    expect(await screen.findByText(/visiteur/)).toBeInTheDocument();
    expect(screen.getByText(new RegExp(TEXTES.sessionExpiree))).toBeInTheDocument();
    expect(window.localStorage.getItem(STORAGE_KEYS.accessToken)).toBeNull();
  });

  it("sans jeton, l'appel demande la connexion sans interroger l'API", async () => {
    const { calls } = mockBackend({ "GET /me/rendez-vous": () => json([]) });
    await expect(authFetch("/me/rendez-vous")).rejects.toMatchObject({ status: 401, message: "Connexion requise." });
    expect(calls).toHaveLength(0);
  });
});

// ------------------------------------------------------------------ autorisations et navigation

describe("Autorisations par rôle", () => {
  it("un responsable voit un refus clair sur une démarche candidat", async () => {
    connecte();
    mockBackend({ "GET /auth/me": () => json(responsable) });
    render(
      <AuthProvider>
        <CandidatGuard>
          <p>Formulaire candidat</p>
        </CandidatGuard>
      </AuthProvider>
    );
    expect(await screen.findByText("Démarche réservée aux candidats")).toBeInTheDocument();
    expect(screen.queryByText("Formulaire candidat")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Aller à l'espace responsable" })).toHaveAttribute("href", "/dashboard/documents");
  });

  it("un visiteur et un candidat accèdent à la démarche", async () => {
    connecte();
    mockBackend({ "GET /auth/me": () => json(candidat) });
    render(
      <AuthProvider>
        <CandidatGuard>
          <p>Formulaire candidat</p>
        </CandidatGuard>
      </AuthProvider>
    );
    expect(await screen.findByText("Formulaire candidat")).toBeInTheDocument();
  });

  it("le back-office demande la connexion à un visiteur, au lieu de rediriger sans rien dire", async () => {
    mockBackend({});
    render(
      <AuthProvider>
        <BackofficePage />
      </AuthProvider>
    );
    expect(await screen.findByText("Connexion requise")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Se connecter" })).toBeInTheDocument();
  });

  it("le back-office refuse un candidat avec un message", async () => {
    connecte();
    mockBackend({ "GET /auth/me": () => json(candidat) });
    render(
      <AuthProvider>
        <BackofficePage />
      </AuthProvider>
    );
    expect(await screen.findByText("Accès refusé")).toBeInTheDocument();
  });
});

const propsSidebar = {
  open: false, conversations: [], activeId: null, disabled: false,
  onClose: () => {}, onSelect: () => {}, onNew: () => {}, onShortcut: () => {},
  onSignIn: () => {}, onSignUp: () => {}, onLogout: () => {},
};

describe("Navigation selon le rôle", () => {
  it("le menu d'un responsable mène à ses trois espaces et masque les démarches candidat", () => {
    render(<Sidebar {...propsSidebar} user={responsable} />);
    const nav = screen.getByRole("navigation");
    expect(within(nav).getByRole("link", { name: "Documents officiels" })).toHaveAttribute("href", "/dashboard/documents");
    expect(within(nav).getByRole("link", { name: "Gestion académique" })).toHaveAttribute("href", "/backoffice");
    expect(within(nav).queryByRole("link", { name: "Préinscription" })).not.toBeInTheDocument();
  });

  it("le menu d'un candidat propose ses démarches, sans l'espace responsable", () => {
    render(<Sidebar {...propsSidebar} user={candidat} />);
    expect(screen.getByRole("link", { name: "Préinscription" })).toHaveAttribute("href", "/preinscription");
    expect(screen.getByRole("link", { name: "Prendre rendez-vous" })).toHaveAttribute("href", "/rendez-vous");
    expect(screen.queryByRole("link", { name: "Gestion académique" })).not.toBeInTheDocument();
  });

  it("un responsable qui se connecte depuis l'assistant rejoint le back-office", async () => {
    window.localStorage.setItem("smartcampus_visitor_token", "vt");
    mockBackend({
      "GET /health": () => json({ status: "ok" }),
      "GET /sessions/me": () => json({ statut: "active" }),
      "POST /auth/login": () => json({ access_token: "jwt-r", token_type: "bearer", expires_in: 3600 }),
      "GET /auth/me": () => json(responsable),
    });
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <ChatApp />
      </AuthProvider>
    );
    await user.click(await screen.findByRole("button", { name: "Se connecter" }));
    const fenetre = await screen.findByRole("dialog");
    await user.type(within(fenetre).getByLabelText("Adresse email"), "resp@iit.tn");
    await user.type(within(fenetre).getByLabelText("Mot de passe"), "motdepasse1");
    await user.click(within(fenetre).getByRole("button", { name: "Se connecter" }));

    await vi.waitFor(() => expect(routeur.push).toHaveBeenCalledWith("/backoffice"));
    expect(await screen.findByText("Sonia Trabelsi")).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ back-office et API

describe("Back-office branché sur les vraies routes", () => {
  it("lit les tarifs au format de l'API (frais_scolarite, statut_publication, validité)", async () => {
    connecte();
    mockBackend({
      "GET /tarifs": () =>
        json([
          {
            id: 4, formation_id: 3, frais_scolarite: "6900.00", devise: "TND", modalites_paiement: "Frais annuels · annuel",
            statut_publication: "publie", valide_du: "2026-09-01", valide_au: null,
          },
        ]),
    });
    expect(await listTarifs()).toEqual([
      expect.objectContaining({
        id: 4, montant: 6900, libelle: "Frais annuels", periodicite: "annuel", statut: "actif", date_debut: "2026-09-01",
      }),
    ]);
  });

  it("envoie un tarif au format attendu par l'API, avec le jeton du responsable", async () => {
    connecte();
    const { calls } = mockBackend({
      "POST /tarifs": (_u, init) => json({ id: 9, ...JSON.parse(String(init.body)) }, 201),
    });
    const cree = await createTarif({
      formation_id: 3, libelle: "Frais annuels", montant: 7200, devise: "tnd", periodicite: "annuel", statut: "actif",
      date_debut: "2027-09-01", date_fin: null,
    });
    expect(JSON.parse(calls[0].body!)).toEqual({
      formation_id: 3, frais_scolarite: 7200, devise: "TND", modalites_paiement: "Frais annuels · annuel",
      statut_publication: "publie", valide_du: "2027-09-01", valide_au: null,
    });
    expect(cree).toMatchObject({ id: 9, montant: 7200, statut: "actif" });
  });

  it("signale les données qui n'ont pas pu être chargées au lieu d'afficher des listes vides", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": () => json(responsable),
      "GET /health": () => json({ status: "ok" }),
      "GET /formations": () => json([]),
      "GET /conditions-admission": () => json([]),
      "GET /tarifs": () => json({ detail: "Accès réservé aux responsables." }, 403),
      "GET /responsable/rendez-vous": () => json([]),
      "GET /responsable/equivalences": () => json([]),
      "GET /responsable/entretiens": () => json([]),
    });
    render(
      <AuthProvider>
        <BackofficePage />
      </AuthProvider>
    );
    const alerte = await screen.findByText(/Certaines données n'ont pas pu être chargées/);
    expect(alerte.closest("[role=alert]")).toHaveTextContent("Tarifs : Accès réservé aux responsables.");
    expect(screen.getByRole("link", { name: "Retour à l'assistant" })).toHaveAttribute("href", "/");
  });

  it("la déconnexion du back-office passe par la déconnexion commune", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": () => json(responsable),
      "GET /health": () => json({ status: "ok" }),
      "GET /formations": () => json([]),
      "GET /conditions-admission": () => json([]),
      "GET /tarifs": () => json([]),
      "GET /responsable/rendez-vous": () => json([]),
      "GET /responsable/equivalences": () => json([]),
      "GET /responsable/entretiens": () => json([]),
    });
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <BackofficePage />
      </AuthProvider>
    );
    await user.click(await screen.findByRole("button", { name: "Se déconnecter" }));
    expect(window.localStorage.getItem(STORAGE_KEYS.accessToken)).toBeNull();
    expect(window.localStorage.getItem(STORAGE_KEYS.role)).toBeNull();
    expect(routeur.replace).toHaveBeenCalledWith("/");
  });
});
