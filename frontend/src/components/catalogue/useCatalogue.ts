"use client";

import { useCallback, useEffect, useState } from "react";
import { listerFormations, messageErreur, type FormationResume } from "@/src/lib/catalogue";

export type EtatCatalogue =
  | { statut: "chargement" }
  | { statut: "erreur"; message: string }
  | { statut: "pret"; formations: FormationResume[] };

export function useCatalogue(): { etat: EtatCatalogue; recharger: () => void } {
  const [etat, setEtat] = useState<EtatCatalogue>({ statut: "chargement" });
  const [essai, setEssai] = useState(0);

  useEffect(() => {
    let annule = false;
    listerFormations()
      .then((formations) => !annule && setEtat({ statut: "pret", formations }))
      .catch((e) => !annule && setEtat({ statut: "erreur", message: messageErreur(e) }));
    return () => {
      annule = true;
    };
  }, [essai]);

  const recharger = useCallback(() => {
    setEtat({ statut: "chargement" });
    setEssai((n) => n + 1);
  }, []);

  return { etat, recharger };
}
