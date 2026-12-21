import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { RendezVousPicker } from "@/src/components/rendezvous/RendezVousPicker";
import { formaterPlage, grouperParJour } from "@/src/lib/rendezvous";
import { STORAGE_KEYS } from "@/src/lib/storage";
import { json, mockBackend } from "./backend";

const preinscription = {
  id: 5, formation_id: 3, formation_nom: "Licence en informatique", statut: "soumise", consentement: true,
  telephone: "+216 20 123 456", date_naissance: "2007-03-14", nationalite: "tunisienne", ville: null,
  niveau_etudes: "bac", diplome_obtenu: "Bac", etablissement_origine: "Lycée", annee_obtention: 2026,
  moyenne: "14.50", motivation: null, champs_manquants: [], date_creation: "2026-12-20T09:00:00Z",
  date_modification: null, date_soumission: "2026-12-21T09:00:00Z",
};

const creneau = (id: number, debut: string, fin: string, lieu: string | null = "Bureau des admissions, IIT Sfax") => ({
  id, responsable_id: 9, debut, fin, lieu_ou_lien: lieu, reserve: false,
});

const creneaux = [
  creneau(11, "2027-01-05T10:00:00+01:00", "2027-01-05T10:30:00+01:00"),
  creneau(12, "2027-01-05T11:00:00+01:00", "2027-01-05T11:30:00+01:00"),
  creneau(13, "2027-01-06T09:00:00+01:00", "2027-01-06T09:30:00+01:00", "https://meet.exemple.tn/iit"),
];

const rdv = {
  id: 21, preinscription_id: 5, creneau_id: 12, responsable_id: 9, responsable_nom: "Mme Trabelsi",
  candidat_nom: "Amal Ben Salah", formation_nom: "Licence en informatique",
  date_heure: "2027-01-05T11:00:00+01:00", fin: "2027-01-05T11:30:00+01:00", statut: "propose",
  lieu_ou_lien: "Bureau des admissions, IIT Sfax",
};

const connecte = () => window.localStorage.setItem(STORAGE_KEYS.accessToken, "jwt-test");
const profil = () => json({ id: 1, email: "amal@exemple.tn", nom: "Ben Salah", prenom: "Amal", role: "candidat" });

function afficher(preinscriptionInitiale?: string) {
  return render(
    <AuthProvider>
      <RendezVousPicker preinscriptionInitiale={preinscriptionInitiale} />
    </AuthProvider>
  );
}

describe("Créneaux (formatage)", () => {
  it("regroupe par jour, dans l'ordre, à l'heure de Tunis", () => {
    const groupes = grouperParJour([creneaux[2], creneaux[1], creneaux[0]]);
    expect(groupes.map((g) => g.jour)).toEqual(["mardi 5 janvier 2027", "mercredi 6 janvier 2027"]);
    expect(groupes[0].creneaux.map((c) => c.id)).toEqual([11, 12]);
    expect(formaterPlage("2027-01-05T09:00:00Z", "2027-01-05T09:30:00Z")).toBe("10:00 – 10:30");
  });
});

describe("Prise de rendez-vous (SA-90)", () => {
  it("affiche les créneaux libres, réserve celui choisi et confirme", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /auth/me": profil,
      "GET /me/preinscriptions": () => json([preinscription]),
      "GET /me/rendez-vous": () => json([]),
      "GET /me/rendez-vous/creneaux": () => json(creneaux),
      "POST /me/rendez-vous": () => json(rdv, 201),
    });
    const user = userEvent.setup();
    afficher("5");

    const groupe = await screen.findByRole("radiogroup", { name: "Créneaux disponibles" });
    expect(within(groupe).getByText("mardi 5 janvier 2027")).toBeInTheDocument();
    expect(within(groupe).getByText("mercredi 6 janvier 2027")).toBeInTheDocument();
    expect(within(groupe).getAllByRole("radio")).toHaveLength(3);
    expect(calls.find((c) => c.key === "GET /me/rendez-vous/creneaux")!.url).toContain("preinscription_id=5");

    const reserver = screen.getByRole("button", { name: "Réserver ce créneau" });
    expect(reserver).toBeDisabled();
    await user.click(within(groupe).getByRole("radio", { name: /11:00 – 11:30/ }));
    await user.click(reserver);

    expect(await screen.findByRole("heading", { name: "Rendez-vous réservé" })).toBeInTheDocument();
    expect(screen.getByText("En attente de confirmation")).toBeInTheDocument();
    expect(screen.getByText("Mme Trabelsi")).toBeInTheDocument();
    expect(screen.getByText("Bureau des admissions, IIT Sfax")).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.key === "POST /me/rendez-vous")!.body!)).toEqual({
      preinscription_id: 5, creneau_id: 12,
    });
  });

  it("prévient quand le créneau n'est plus libre et recharge la liste", async () => {
    connecte();
    let appels = 0;
    mockBackend({
      "GET /auth/me": profil,
      "GET /me/preinscriptions": () => json([preinscription]),
      "GET /me/rendez-vous": () => json([]),
      "GET /me/rendez-vous/creneaux": () => json(appels++ === 0 ? creneaux : creneaux.filter((c) => c.id !== 12)),
      "POST /me/rendez-vous": () =>
        json({ detail: "Ce créneau vient d'être réservé : choisissez-en un autre." }, 409),
    });
    const user = userEvent.setup();
    afficher();

    const groupe = await screen.findByRole("radiogroup", { name: "Créneaux disponibles" });
    await user.click(within(groupe).getByRole("radio", { name: /11:00 – 11:30/ }));
    await user.click(screen.getByRole("button", { name: "Réserver ce créneau" }));

    expect(await screen.findByText(/Ce créneau vient d'être réservé : choisissez-en un autre/)).toBeInTheDocument();
    const nouveau = await screen.findByRole("radiogroup", { name: "Créneaux disponibles" });
    expect(within(nouveau).getAllByRole("radio")).toHaveLength(2);
    expect(within(nouveau).queryByRole("radio", { name: /11:00 – 11:30/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Réserver ce créneau" })).toBeDisabled();
    expect(screen.queryByRole("heading", { name: "Rendez-vous réservé" })).not.toBeInTheDocument();
  });

  it("montre le rendez-vous déjà pris au lieu des créneaux", async () => {
    connecte();
    const { calls } = mockBackend({
      "GET /auth/me": profil,
      "GET /me/preinscriptions": () => json([preinscription]),
      "GET /me/rendez-vous": () => json([{ ...rdv, statut: "confirme" }]),
    });
    afficher();

    expect(await screen.findByText(/Vous avez déjà un rendez-vous pour cette préinscription/)).toBeInTheDocument();
    expect(screen.getAllByText(/Confirmé|confirmé/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
    expect(calls.some((c) => c.key === "GET /me/rendez-vous/creneaux")).toBe(false);
  });

  it("indique qu'aucun créneau n'est libre", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": profil,
      "GET /me/preinscriptions": () => json([preinscription]),
      "GET /me/rendez-vous": () => json([]),
      "GET /me/rendez-vous/creneaux": () => json([]),
    });
    afficher();
    expect(await screen.findByText(/Aucun créneau libre pour le moment/)).toBeInTheDocument();
  });

  it("renvoie vers la préinscription quand aucune demande n'est soumise", async () => {
    connecte();
    mockBackend({
      "GET /auth/me": profil,
      "GET /me/preinscriptions": () => json([{ ...preinscription, statut: "brouillon" }]),
      "GET /me/rendez-vous": () => json([]),
    });
    afficher();

    expect(await screen.findByRole("heading", { name: "Aucune préinscription soumise" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Terminer ma préinscription" })).toHaveAttribute("href", "/preinscription");
  });

  it("demande la connexion au visiteur", async () => {
    const { calls } = mockBackend({});
    afficher();
    expect(await screen.findByRole("heading", { name: "Connexion nécessaire" })).toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith("GET /me/"))).toBe(false);
  });
});