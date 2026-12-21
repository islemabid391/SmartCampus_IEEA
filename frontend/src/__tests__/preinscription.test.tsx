import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { PreinscriptionForm } from "@/src/components/preinscription/PreinscriptionForm";
import { SAISIE_VIDE, verifierSaisie, versInformations } from "@/src/lib/preinscription";
import { STORAGE_KEYS } from "@/src/lib/storage";
import { json, mockBackend } from "./backend";

const formations = [
  {
    id: 3, code: "LI", nom: "Licence en informatique", cycle: "licence", duree_annees: 3, modalites: null,
    langue: null, description: null, etablissement: { id: 1, code: "IIT", nom: "Institut International de Technologie" },
    specialites: [], tarif: null,
  },
  {
    id: 4, code: "GL", nom: "Génie logiciel", cycle: "ingenieur", duree_annees: 3, modalites: null,
    langue: null, description: null, etablissement: { id: 1, code: "IIT", nom: "Institut International de Technologie" },
    specialites: [], tarif: null,
  },
];

const base = {
  id: 5, formation_id: 3, formation_nom: "Licence en informatique", statut: "brouillon", consentement: false,
  telephone: "+216 20 123 456", date_naissance: "2007-03-14", nationalite: "tunisienne", ville: null,
  niveau_etudes: "bac", diplome_obtenu: "Baccalauréat mathématiques", etablissement_origine: "Lycée pilote de Sfax",
  annee_obtention: 2026, moyenne: "14.50", motivation: null, champs_manquants: [],
  date_creation: "2026-12-20T09:00:00Z", date_modification: null, date_soumission: null,
};

const connecte = () => window.localStorage.setItem(STORAGE_KEYS.accessToken, "jwt-test");
const profil = () => json({ id: 1, email: "amal@exemple.tn", nom: "Ben Salah", prenom: "Amal", role: "candidat" });

function afficher(formation?: string) {
  return render(
    <AuthProvider>
      <PreinscriptionForm formationInitiale={formation} />
    </AuthProvider>
  );
}

async function remplir(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Téléphone"), "+216 20 123 456");
  await user.type(screen.getByLabelText("Date de naissance"), "2007-03-14");
  await user.type(screen.getByLabelText("Nationalité"), "tunisienne");
  await user.selectOptions(screen.getByLabelText("Niveau d'études"), "bac");
  await user.type(screen.getByLabelText("Dernier diplôme obtenu"), "Baccalauréat mathématiques");
  await user.type(screen.getByLabelText("Établissement d'origine"), "Lycée pilote de Sfax");
  await user.type(screen.getByLabelText("Année d'obtention"), "2026");
  await user.type(screen.getByLabelText("Moyenne obtenue (sur 20)"), "14,5");
}

describe("Contrôles de la préinscription (mêmes règles que le Backend)", () => {
  const aujourdhui = new Date("2026-12-21T12:00:00");
  const valide = {
    ...SAISIE_VIDE, telephone: "+216 20 123 456", date_naissance: "2007-03-14", nationalite: "tunisienne",
    niveau_etudes: "bac", diplome_obtenu: "Bac", etablissement_origine: "Lycée", annee_obtention: "2026", moyenne: "14,5",
  };

  it("accepte une saisie complète", () => {
    expect(verifierSaisie(valide, aujourdhui)).toEqual({});
  });

  it("signale les champs obligatoires vides", () => {
    expect(Object.keys(verifierSaisie(SAISIE_VIDE, aujourdhui))).toEqual([
      "telephone", "date_naissance", "nationalite", "niveau_etudes",
      "diplome_obtenu", "etablissement_origine", "annee_obtention", "moyenne",
    ]);
  });

  it("refuse un téléphone, un âge, une année ou une moyenne invalides", () => {
    const e = verifierSaisie(
      { ...valide, telephone: "12ab", date_naissance: "2020-01-01", annee_obtention: "1975", moyenne: "21" },
      aujourdhui
    );
    expect(Object.keys(e).sort()).toEqual(["annee_obtention", "date_naissance", "moyenne", "telephone"]);
    expect(verifierSaisie({ ...valide, moyenne: "14,555" }, aujourdhui).moyenne).toBeDefined();
    expect(verifierSaisie({ ...valide, annee_obtention: "2028" }, aujourdhui).annee_obtention).toBeDefined();
  });

  it("convertit la saisie pour l'API", () => {
    expect(versInformations({ ...valide, ville: "  ", nationalite: " tunisienne  " })).toMatchObject({
      moyenne: 14.5, annee_obtention: 2026, ville: null, nationalite: "tunisienne", motivation: null,
    });
  });
});

describe("Parcours de préinscription (SA-89)", () => {
  it("affiche le récapitulatif, demande le consentement puis soumet la préinscription", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /auth/me": profil,
      "GET /formations": () => json(formations),
      "GET /me/preinscriptions": () => json([]),
      "POST /me/preinscriptions": () => json(base, 201),
      "POST /me/preinscriptions/5/soumettre": () =>
        json({ ...base, statut: "soumise", consentement: true, date_soumission: "2026-12-21T10:00:00Z" }),
    });
    const user = userEvent.setup();
    afficher("3");

    expect(await screen.findByLabelText("Formation choisie")).toHaveValue("3");
    await remplir(user);
    await user.click(screen.getByRole("button", { name: "Vérifier le récapitulatif" }));

    const recap = await screen.findByRole("region", { name: "Récapitulatif de votre préinscription" });
    expect(within(recap).getByText("Licence en informatique (Institut International de Technologie)")).toBeInTheDocument();
    expect(within(recap).getByText("14 mars 2007")).toBeInTheDocument();
    expect(within(recap).getByText("Baccalauréat")).toBeInTheDocument();
    expect(within(recap).getByText("14,5 / 20")).toBeInTheDocument();

    const soumettre = screen.getByRole("button", { name: "Soumettre ma préinscription" });
    expect(soumettre).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /Je certifie l'exactitude/ }));
    await user.click(soumettre);

    expect(await screen.findByRole("heading", { name: "Préinscription soumise" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Choisir un rendez-vous" })).toHaveAttribute("href", "/rendez-vous?preinscription=5");

    const creation = calls.find((c) => c.key === "POST /me/preinscriptions");
    expect(JSON.parse(creation!.body!)).toEqual({
      formation_id: 3, telephone: "+216 20 123 456", date_naissance: "2007-03-14", nationalite: "tunisienne",
      ville: null, niveau_etudes: "bac", diplome_obtenu: "Baccalauréat mathématiques",
      etablissement_origine: "Lycée pilote de Sfax", annee_obtention: 2026, moyenne: 14.5, motivation: null,
    });
    const soumission = calls.find((c) => c.key === "POST /me/preinscriptions/5/soumettre");
    expect(JSON.parse(soumission!.body!)).toEqual({ consentement: true });
  });

  it("bloque le récapitulatif tant que des informations obligatoires manquent", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /auth/me": profil,
      "GET /formations": () => json(formations),
      "GET /me/preinscriptions": () => json([]),
    });
    const user = userEvent.setup();
    afficher();

    await user.click(await screen.findByRole("button", { name: "Vérifier le récapitulatif" }));
    expect(await screen.findByText("Choisissez une formation.")).toBeInTheDocument();
    expect(screen.getAllByText("À renseigner")).toHaveLength(8);
    expect(screen.getByText(/manquantes ou invalides/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /Récapitulatif/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);
  });

  it("reprend le brouillon existant et le met à jour avant la soumission", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /auth/me": profil,
      "GET /formations": () => json(formations),
      "GET /me/preinscriptions": () => json([base]),
      "PUT /me/preinscriptions/5": (_u, init) => json({ ...base, ...JSON.parse(String(init.body)) }),
      "POST /me/preinscriptions/5/soumettre": () => json({ ...base, statut: "soumise", consentement: true }),
    });
    const user = userEvent.setup();
    afficher("3");

    expect(await screen.findByDisplayValue("Lycée pilote de Sfax")).toBeInTheDocument();
    expect(screen.getByLabelText("Moyenne obtenue (sur 20)")).toHaveValue("14,5");
    expect(screen.getByText(/Votre brouillon enregistré a été repris/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Ville (facultatif)"), "Sfax");
    await user.click(screen.getByRole("button", { name: "Vérifier le récapitulatif" }));
    await user.click(await screen.findByRole("checkbox", { name: /Je certifie/ }));
    await user.click(screen.getByRole("button", { name: "Soumettre ma préinscription" }));

    expect(await screen.findByRole("heading", { name: "Préinscription soumise" })).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /me/preinscriptions")).toBe(false);
    expect(JSON.parse(calls.find((c) => c.key === "PUT /me/preinscriptions/5")!.body!).ville).toBe("Sfax");
  });

  it("signale une préinscription déjà soumise pour la formation choisie", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": profil,
      "GET /formations": () => json(formations),
      "GET /me/preinscriptions": () =>
        json([{ ...base, statut: "soumise", date_soumission: "2026-12-10T10:00:00Z" }]),
    });
    afficher("3");

    expect(await screen.findByText(/déjà soumis une préinscription pour cette formation le 10 décembre 2026/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Choisir un rendez-vous" })).toHaveAttribute("href", "/rendez-vous?preinscription=5");
    expect(screen.queryByLabelText("Téléphone")).not.toBeInTheDocument();
  });

  it("affiche le message du Backend quand la soumission est refusée", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": profil,
      "GET /formations": () => json(formations),
      "GET /me/preinscriptions": () => json([base]),
      "PUT /me/preinscriptions/5": () => json(base),
      "POST /me/preinscriptions/5/soumettre": () =>
        json({ detail: { message: "Informations obligatoires manquantes.", champs_manquants: ["moyenne"] } }, 422),
    });
    const user = userEvent.setup();
    afficher("3");

    await screen.findByDisplayValue("Lycée pilote de Sfax");
    await user.click(screen.getByRole("button", { name: "Vérifier le récapitulatif" }));
    await user.click(await screen.findByRole("checkbox", { name: /Je certifie/ }));
    await user.click(screen.getByRole("button", { name: "Soumettre ma préinscription" }));

    expect(await screen.findByText("Informations obligatoires manquantes.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Soumettre ma préinscription" })).toBeInTheDocument();
  });

  it("demande la connexion avant d'envoyer quoi que ce soit", async () => {
    const { calls } = mockBackend({ "GET /formations": () => json(formations) });
    const user = userEvent.setup();
    afficher("3");

    await screen.findByLabelText("Formation choisie");
    await remplir(user);
    await user.click(screen.getByRole("button", { name: "Vérifier le récapitulatif" }));
    await user.click(await screen.findByRole("checkbox", { name: /Je certifie/ }));
    await user.click(screen.getByRole("button", { name: "Soumettre ma préinscription" }));

    expect(await screen.findByText(/Connectez-vous pour enregistrer et soumettre/)).toBeInTheDocument();
    expect(calls.some((c) => c.key.includes("/me/preinscriptions"))).toBe(false);
  });
});