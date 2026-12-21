import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { FormationFiche } from "@/src/components/catalogue/FormationFiche";
import { FormationsList } from "@/src/components/catalogue/FormationsList";
import { TarifsTable } from "@/src/components/catalogue/TarifsTable";
import { formaterMontant, libelleCondition } from "@/src/lib/catalogue";
import { json, mockBackend } from "./backend";

const tarif = { frais_scolarite: "3500.00", devise: "TND", modalites_paiement: "3 tranches", valide_du: null, valide_au: null };
const formations = [
  {
    id: 1, code: "LI", nom: "Licence en informatique", cycle: "licence", duree_annees: 3,
    modalites: null, langue: "Français", description: null,
    etablissement: { id: 1, code: "IIT", nom: "Institut" }, specialites: ["Data"], tarif,
  },
  {
    id: 2, code: "GE", nom: "Cycle ingénieur gestion", cycle: "ingenieur", duree_annees: 5,
    modalites: null, langue: null, description: null,
    etablissement: { id: 2, code: "ISB", nom: "Business" }, specialites: [], tarif: null,
  },
];
const detail = {
  ...formations[0], debouches: "Analyste", source_url: null,
  programme: [{ nom: "Data", description: "Analyse de données" }],
  prerequis: [{ type: "moyenne", description: "Moyenne du bac", valeur_min: "12.00", niveau_requis: null }],
  tarifs: [tarif], passerelles: [],
};

describe("Outils d'affichage", () => {
  it("formate les montants et les prérequis", () => {
    expect(formaterMontant("3500.00", "TND")).toBe("3 500 TND");
    expect(libelleCondition({ type: "moyenne", description: "Moyenne du bac", valeur_min: "12.00", niveau_requis: null })).toBe("Moyenne du bac : minimum 12");
  });
});

describe("Catalogue des formations", () => {
  it("liste les formations et filtre par établissement", async () => {
    mockBackend({ "GET /formations": () => json(formations) });
    render(<FormationsList />);
    expect(await screen.findByText("Licence en informatique")).toBeInTheDocument();
    expect(screen.getByText("Frais : 3 500 TND")).toBeInTheDocument();
    expect(screen.getByText("Frais : nous consulter")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Établissement"), "ISB");
    expect(screen.queryByText("Licence en informatique")).not.toBeInTheDocument();
    expect(screen.getByText("Cycle ingénieur gestion")).toBeInTheDocument();
  });

  it("filtre par texte sans tenir compte des accents", async () => {
    mockBackend({ "GET /formations": () => json(formations) });
    render(<FormationsList />);
    await screen.findByText("Licence en informatique");
    await userEvent.type(screen.getByLabelText("Rechercher"), "INGENIEUR");
    expect(screen.queryByText("Licence en informatique")).not.toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Rechercher"));
    await userEvent.type(screen.getByLabelText("Rechercher"), "zzz");
    expect(screen.getByText(/Aucune formation ne correspond/)).toBeInTheDocument();
  });

  it("propose de réessayer quand le serveur échoue", async () => {
    mockBackend({ "GET /formations": () => json({ detail: "Panne" }, 500) });
    render(<FormationsList />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Panne");
    expect(screen.getByRole("button", { name: "Réessayer" })).toBeInTheDocument();
  });
});

describe("Fiche formation", () => {
  it("affiche programme, prérequis, frais et modalités", async () => {
    mockBackend({ "GET /formations/1": () => json(detail) });
    render(<FormationFiche id="1" />);
    expect(await screen.findByRole("heading", { name: "Licence en informatique" })).toBeInTheDocument();
    const prerequis = screen.getByRole("region", { name: /Prérequis/ });
    expect(within(prerequis).getByText(/Moyenne du bac : minimum 12/)).toBeInTheDocument();
    const frais = screen.getByRole("region", { name: /Frais de scolarité/ });
    expect(within(frais).getByText("3 500 TND")).toBeInTheDocument();
    expect(within(frais).getByText(/Paiement : 3 tranches/)).toBeInTheDocument();
    expect(screen.getByText(/Analyse de données/)).toBeInTheDocument();
  });

  it("indique une formation introuvable", async () => {
    mockBackend({ "GET /formations/9": () => json({ detail: "Formation introuvable" }, 404) });
    render(<FormationFiche id="9" />);
    await waitFor(() => expect(screen.getByText(/n'existe pas/)).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Retour au catalogue" })).toHaveAttribute("href", "/formations");
  });
});

describe("Page des tarifs", () => {
  it("affiche un tableau avec les frais et les modalités", async () => {
    mockBackend({ "GET /formations": () => json(formations) });
    render(<TarifsTable />);
    const ligne = (await screen.findByRole("row", { name: /Licence en informatique/ }));
    expect(within(ligne).getByText("3 500 TND")).toBeInTheDocument();
    expect(within(ligne).getByText("3 tranches")).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Cycle ingénieur gestion/ })).toHaveTextContent("Nous consulter");
  });
});
