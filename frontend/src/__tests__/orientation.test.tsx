import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { OrientationForm } from "@/src/components/orientation/OrientationForm";
import { listeInterets } from "@/src/lib/orientation";
import { json, mockBackend } from "./backend";

const reco = {
  formation_id: 1, code: "LI", nom: "Licence en informatique", cycle: "licence", duree_annees: 3,
  etablissement: { code: "IIT", nom: "Institut" }, score: 100, compatibilite: "forte",
  raisons: ["le domaine qui vous intéresse est au cœur de la formation"],
  prerequis: ["Étude du dossier"], a_verifier: ["moyenne minimale de 12/20 (votre moyenne n'est pas connue)"],
};
const complet = {
  complet: true, informations_manquantes: [], question: null, recommandations: [reco],
  ecartees: [{ formation_id: 3, nom: "Cycle ingénieur", etablissement: "IIT", raison: "accessible à partir de bac+2" }],
  avertissement: "Une recommandation n'est pas une décision d'admission.", regles: "orientation-v1",
};

async function remplir(user: ReturnType<typeof userEvent.setup>) {
  await user.selectOptions(screen.getByLabelText("Niveau d'études actuel"), "Terminale");
  await user.selectOptions(screen.getByLabelText(/section du baccalauréat/), "Mathématiques");
  await user.type(screen.getByLabelText("Domaine qui vous intéresse"), "informatique, gestion");
  await user.type(screen.getByLabelText("Objectif"), "Licence");
  await user.type(screen.getByLabelText(/Moyenne/), "14,5");
}

describe("Orientation personnalisée", () => {
  it("découpe les centres d'intérêt", () => {
    expect(listeInterets(" informatique, gestion ;  ")).toEqual(["informatique", "gestion"]);
    expect(listeInterets("a,b,c,d,e,f")).toHaveLength(5);
  });

  it("envoie le profil et affiche les formations avec leurs raisons", async () => {
    let corps = "";
    mockBackend({ "POST /orientation": (_u, init) => ((corps = String(init.body)), json(complet)) });
    const user = userEvent.setup();
    render(<OrientationForm />);
    await remplir(user);
    await user.click(screen.getByRole("button", { name: "Voir les formations recommandées" }));

    expect(await screen.findByRole("heading", { name: "Formations recommandées" })).toBeInTheDocument();
    expect(JSON.parse(corps)).toEqual({
      niveau_scolaire: "Terminale", section_bac: "Mathématiques",
      centres_interet: ["informatique", "gestion"], objectif_professionnel: "Licence", moyenne: 14.5,
    });
    expect(screen.getByText(/Compatibilité forte \(100\/100\)/)).toBeInTheDocument();
    expect(screen.getByText(/au cœur de la formation/)).toBeInTheDocument();
    expect(screen.getByText("Étude du dossier")).toBeInTheDocument();
    expect(screen.getByText(/moyenne n'est pas connue/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Voir la fiche : Licence en informatique" })).toHaveAttribute("href", "/formations/1");
    expect(screen.getByText(/accessible à partir de bac\+2/)).toBeInTheDocument();
    expect(screen.getByText(/pas une décision d'admission/)).toBeInTheDocument();
  });

  it("affiche les questions de l'agent quand le profil est incomplet", async () => {
    mockBackend({
      "POST /orientation": () =>
        json({
          complet: false, question: "Quelle est la section de votre baccalauréat ?",
          informations_manquantes: [
            { champ: "section_bac", libelle: "diplôme", question: "Quelle est la section de votre baccalauréat ?" },
          ],
          recommandations: [], ecartees: [], avertissement: "x", regles: "v1",
        }),
    });
    const user = userEvent.setup();
    render(<OrientationForm />);
    await user.selectOptions(screen.getByLabelText("Niveau d'études actuel"), "Terminale");
    await user.click(screen.getByRole("button", { name: "Voir les formations recommandées" }));

    const bloc = await screen.findByRole("heading", { name: "Il nous manque quelques informations" });
    expect(bloc).toBeInTheDocument();
    expect(screen.getAllByText("Quelle est la section de votre baccalauréat ?").length).toBeGreaterThan(0);
    expect(screen.getByText("À renseigner")).toBeInTheDocument();
  });

  it("refuse une moyenne hors de 0 à 20 sans appeler le serveur", async () => {
    const { calls } = mockBackend({ "POST /orientation": () => json(complet) });
    const user = userEvent.setup();
    render(<OrientationForm />);
    await user.type(screen.getByLabelText(/Moyenne/), "25");
    await user.click(screen.getByRole("button", { name: "Voir les formations recommandées" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("entre 0 et 20");
    expect(calls).toHaveLength(0);
  });

  it("signale une erreur du serveur", async () => {
    mockBackend({ "POST /orientation": () => json({ detail: "Panne" }, 500) });
    const user = userEvent.setup();
    render(<OrientationForm />);
    await user.click(screen.getByRole("button", { name: "Voir les formations recommandées" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Panne");
  });

  it("indique quand aucune formation ne correspond", async () => {
    mockBackend({ "POST /orientation": () => json({ ...complet, recommandations: [], ecartees: [] }) });
    const user = userEvent.setup();
    render(<OrientationForm />);
    await user.click(screen.getByRole("button", { name: "Voir les formations recommandées" }));
    expect(await screen.findByRole("heading", { name: "Aucune formation recommandée" })).toBeInTheDocument();
    expect(within(screen.getByRole("status")).getByText(/Aucune formation publiée/)).toBeInTheDocument();
  });
});
