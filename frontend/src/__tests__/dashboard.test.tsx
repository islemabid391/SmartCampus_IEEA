import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { DocumentsManager } from "@/src/components/dashboard/DocumentsManager";
import { ResponsableGuard } from "@/src/components/dashboard/ResponsableGuard";
import { SuiviTraitement } from "@/src/components/dashboard/SuiviTraitement";
import { STORAGE_KEYS } from "@/src/lib/storage";
import { json, mockBackend } from "./backend";

const connecte = () => window.localStorage.setItem(STORAGE_KEYS.accessToken, "jwt-test");
const profil = (role: string) => () =>
  json({ id: 1, email: "resp@exemple.tn", nom: "Trabelsi", prenom: "Sami", role });

const doc = (over: Record<string, unknown> = {}) => ({
  id: 1, etablissement_id: 1, formation_id: null, titre: "Brochure IIT 2026", type_document: "brochure",
  langue: "fr", statut_publication: "brouillon", date_creation: "2026-12-20T09:00:00Z",
  date_maj: "2026-12-20T09:00:00Z", ...over,
});
const detail = (over: Record<string, unknown> = {}) => ({
  ...doc(over),
  versions: [{ id: 10, numero_version: 2, nom_fichier: "b.pdf", format: "pdf", taille_octets: 1200,
    est_courante: true, commentaire: null, date_import: "2026-12-20T09:00:00Z" }],
});

function afficher(ui: React.ReactElement) {
  return render(<AuthProvider>{ui}</AuthProvider>);
}

describe("Accès à l'espace responsable", () => {
  it("invite un visiteur à se connecter", async () => {
    mockBackend({});
    afficher(<ResponsableGuard><p>contenu secret</p></ResponsableGuard>);
    expect(await screen.findByRole("button", { name: "Se connecter" })).toBeInTheDocument();
    expect(screen.queryByText("contenu secret")).not.toBeInTheDocument();
  });

  it("refuse l'accès à un candidat", async () => {
    connecte();
    mockBackend({ "GET /auth/me": profil("candidat") });
    afficher(<ResponsableGuard><p>contenu secret</p></ResponsableGuard>);
    expect(await screen.findByText("Accès refusé")).toBeInTheDocument();
    expect(screen.queryByText("contenu secret")).not.toBeInTheDocument();
  });

  it("laisse passer un responsable", async () => {
    connecte();
    mockBackend({ "GET /auth/me": profil("responsable") });
    afficher(<ResponsableGuard><p>contenu secret</p></ResponsableGuard>);
    expect(await screen.findByText("contenu secret")).toBeInTheDocument();
  });
});

describe("Gestion des documents (SA-93)", () => {
  it("liste les documents avec catégorie, version et statut, puis filtre par titre", async () => {
    connecte();
    mockBackend({
      "GET /documents": () => json([doc(), doc({ id: 2, titre: "Règlement intérieur", type_document: "reglement", statut_publication: "publie" })]),
      "GET /documents/1": () => json(detail()),
      "GET /documents/2": () => json(detail({ id: 2, titre: "Règlement intérieur" })),
    });
    render(<DocumentsManager />);
    const ligne = (await screen.findByText("Brochure IIT 2026")).closest("tr")!;
    expect(within(ligne).getByText("Brochure")).toBeInTheDocument();
    expect(within(ligne).getByText("v2")).toBeInTheDocument();
    expect(within(ligne).getByText("Brouillon")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Publié")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Rechercher"), "REGLEMENT");
    expect(screen.queryByText("Brochure IIT 2026")).not.toBeInTheDocument();
    expect(screen.getByText("Règlement intérieur")).toBeInTheDocument();
  });

  it("publie un document puis recharge la liste", async () => {
    connecte();
    let statut = "brouillon";
    const { calls } = mockBackend({
      "GET /documents": () => json([doc({ statut_publication: statut })]),
      "GET /documents/1": () => json(detail({ statut_publication: statut })),
      "POST /documents/1/publier": () => {
        statut = "publie";
        return json(doc({ statut_publication: "publie" }));
      },
    });
    render(<DocumentsManager />);
    await userEvent.click(await screen.findByRole("button", { name: "Publier Brochure IIT 2026" }));
    expect(await screen.findByText(/est publié/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Publier Brochure IIT 2026" })).toBeDisabled());
    expect(calls.some((c) => c.key === "POST /documents/1/publier")).toBe(true);
  });

  it("demande confirmation avant de retirer un document", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /documents": () => json([doc({ statut_publication: "publie" })]),
      "GET /documents/1": () => json(detail({ statut_publication: "publie" })),
      "POST /documents/1/retirer": () => json(doc({ statut_publication: "archive" })),
    });
    render(<DocumentsManager />);
    await userEvent.click(await screen.findByRole("button", { name: "Retirer Brochure IIT 2026" }));
    expect(calls.some((c) => c.key === "POST /documents/1/retirer")).toBe(false);
    await userEvent.click(await screen.findByRole("button", { name: "Retirer le document" }));
    expect(await screen.findByText(/est retiré/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /documents/1/retirer")).toBe(true);
  });

  it("importe un document en envoyant le fichier", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /documents": () => json([]),
      "POST /documents": () => json(detail(), 201),
    });
    render(<DocumentsManager />);
    expect(await screen.findByText(/Aucun document pour le moment/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Importer un document" }));
    await userEvent.type(await screen.findByLabelText("Titre"), "Brochure IIT 2026");
    await userEvent.upload(screen.getByLabelText(/Fichier/), new File(["contenu"], "brochure.pdf", { type: "application/pdf" }));
    await userEvent.click(screen.getByRole("button", { name: "Importer" }));
    expect(await screen.findByText(/importé en brouillon/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /documents")).toBe(true);
  });

  it("refuse l'importation sans fichier", async () => {
    connecte();
    const { calls } = mockBackend({ "GET /documents": () => json([]) });
    render(<DocumentsManager />);
    await userEvent.click(await screen.findByRole("button", { name: "Importer un document" }));
    await userEvent.type(await screen.findByLabelText("Titre"), "Brochure IIT 2026");
    await userEvent.click(screen.getByRole("button", { name: "Importer" }));
    expect(await screen.findByText(/Choisissez un fichier/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /documents")).toBe(false);
  });

  it("affiche l'erreur du serveur avec un bouton Réessayer", async () => {
    connecte();
    mockBackend({ "GET /documents": () => json({ detail: "Base indisponible" }, 500) });
    render(<DocumentsManager />);
    expect(await screen.findByText(/Base indisponible/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Réessayer" })).toBeInTheDocument();
  });
});

describe("Suivi du traitement (SA-94)", () => {
  const etat = { worker_actif: true, en_attente: 0, en_cours: 0, termine: 1, echec: 1 };
  const tache = (over: Record<string, unknown>) => ({
    id: 1, document_id: 1, version_id: 10, type_operation: "ajout", statut: "termine", nb_chunks: 12,
    nb_tentatives: 1, message_erreur: null, date_debut: "2026-12-20T09:00:00Z", date_fin: "2026-12-20T09:01:00Z", ...over,
  });

  function routes(taches: unknown[], extra: Parameters<typeof mockBackend>[0] = {}) {
    return {
      "GET /synchronisation/etat": () => json(etat),
      "GET /synchronisation/taches": () => json(taches),
      "GET /documents": () => json([doc(), doc({ id: 2, titre: "Tarifs 2026", type_document: "tarifs" }), doc({ id: 3, titre: "FAQ" })]),
      ...extra,
    };
  }

  it("montre le statut de chaque document, les erreurs et le compteur", async () => {
    connecte();
    mockBackend(routes([
      tache({ id: 2, document_id: 2, statut: "echec", nb_chunks: 0, message_erreur: "Embedding indisponible" }),
      tache({ id: 1, document_id: 1 }),
    ]));
    render(<SuiviTraitement />);
    const brochure = (await screen.findByText("Brochure IIT 2026")).closest("tr")!;
    expect(within(brochure).getByText("Terminé")).toBeInTheDocument();
    expect(within(brochure).getByText(/12 passages/)).toBeInTheDocument();
    const tarifs = screen.getByText("Tarifs 2026").closest("tr")!;
    expect(within(tarifs).getByText("Échec")).toBeInTheDocument();
    expect(within(tarifs).getByText("Embedding indisponible")).toBeInTheDocument();
    expect(within(screen.getByText("FAQ").closest("tr")!).getByText("Non traité")).toBeInTheDocument();
    expect(screen.getByText("Traitement automatique actif")).toBeInTheDocument();
  });

  it("relance un traitement échoué", async () => {
    connecte();
    const { calls } = mockBackend(routes(
      [tache({ id: 2, document_id: 2, statut: "echec", message_erreur: "Panne" })],
      { "POST /synchronisation/taches/2/relancer": () => json(tache({ id: 2, document_id: 2, statut: "en_attente" })) }
    ));
    render(<SuiviTraitement />);
    await userEvent.click(await screen.findByRole("button", { name: /Relancer le traitement de Tarifs 2026/ }));
    expect(await screen.findByText(/repasse en attente/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /synchronisation/taches/2/relancer")).toBe(true);
  });

  it("affiche le refus du serveur quand une relance est impossible", async () => {
    connecte();
    mockBackend(routes(
      [tache({ id: 2, document_id: 2, statut: "echec" })],
      { "POST /synchronisation/taches/2/relancer": () => json({ detail: "Une autre tâche est déjà en attente pour ce document." }, 409) }
    ));
    render(<SuiviTraitement />);
    await userEvent.click(await screen.findByRole("button", { name: /Relancer le traitement/ }));
    expect(await screen.findByText(/déjà en attente/)).toBeInTheDocument();
  });

  it("affiche l'historique de mise à jour d'un document", async () => {
    connecte();
    mockBackend(routes([tache({ id: 1, document_id: 1 })], {
      "GET /documents/1/historique": () => json([
        { id: 5, document_id: 1, version_id: null, objet: "document", type_operation: "modification",
          utilisateur_id: 1, details: { champs: { titre: { avant: "Brochure", apres: "Brochure IIT 2026" } } },
          tache_id: null, date_changement: "2026-12-20T10:00:00Z" },
        { id: 4, document_id: 1, version_id: 10, objet: "version", type_operation: "ajout",
          utilisateur_id: 1, details: { numero_version: 1, nom_fichier: "b.pdf" }, tache_id: 1,
          date_changement: "2026-12-20T09:00:00Z" },
      ]),
    }));
    render(<SuiviTraitement />);
    await userEvent.click(await screen.findByRole("button", { name: "Historique de Brochure IIT 2026" }));
    expect(await screen.findByText("titre : Brochure → Brochure IIT 2026")).toBeInTheDocument();
    expect(screen.getByText("version 1 · b.pdf")).toBeInTheDocument();
    expect(screen.getByText("Traitement #1")).toBeInTheDocument();
  });
});
