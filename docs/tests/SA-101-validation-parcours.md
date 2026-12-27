# SA-101 : validation des parcours complets de Smart Campus

Objectif : exécuter les principaux scénarios réels de bout en bout et vérifier qu'ils fonctionnent
ensemble (interface → API → base), pas seulement module par module.

## 1. Tests automatiques

Fichier : `backend/tests/test_parcours_complets.py`. Chaque test enchaîne les vraies routes HTTP,
avec la vraie base. Seuls les modèles externes (LLM, embeddings) sont remplacés pour que le résultat
soit reproductible.

Lancer :

```
docker compose exec backend python -m pytest tests/test_parcours_complets.py -v
```

| # | Parcours | Étapes vérifiées |
|---|----------|------------------|
| 1 | Conversation et orientation | catalogue public, fiche formation, session visiteur, conversation, mémoire du profil, orientation incomplète puis complète |
| 2a | Préinscription (interface) | brouillon, informations, soumission, suivi, dossier verrouillé, isolation entre candidats |
| 2b | Préinscription (agent) | collecte, récapitulatif sans écriture, confirmation du candidat, aucune double écriture |
| 3 | Réservation | création d'un créneau, réservation, créneau bloqué pour un second candidat, confirmation, annulation, créneau libéré |
| 3b | Réservation refusée | pas de rendez-vous sans préinscription soumise |
| 4 | Équivalence | dossier, matières, analyse, rapport indicatif, décision du responsable, rapport final, isolation |
| 5 | Entretien | préinscription requise, questions sans réponse visible, déroulé complet, rapport candidat, évaluation du responsable, isolation |
| 6 | Document modifié puis réindexé | ajout, publication, indexation, nouvelle version, ancienne version masquée, réindexation, historique, retrait |

## 2. Anomalie trouvée et corrigée

Le parcours d'équivalence échouait au moment de l'analyse : `generer_rapport` lisait
`matiere_candidat_id` sur chaque correspondance, mais la classe `CorrespondanceMatiere`
(`app/services/comparaison_service.py`) ne le contenait pas. L'API répondait par une erreur 500
dès qu'un dossier contenait au moins une matière. Les tests existants ne le voyaient pas parce
qu'ils remplaçaient `generer_rapport` par un faux.

Correction : la classe porte maintenant `matiere_candidat_id`, renseigné pendant la comparaison.
Le test du parcours 4 vérifie que chaque ligne du rapport est reliée à une matière du dossier.

## 3. Vérification manuelle avec le vrai modèle (Ollama)

À faire une fois avec la pile complète (`docker compose up`, Ollama démarré, interface sur
`http://localhost:3002`). Cocher et noter la date.

| Scénario | Quoi faire | Résultat attendu | OK |
|----------|-----------|------------------|----|
| Conversation | Poser « Quelles formations propose l'IIT ? » | Réponse avec sources officielles, pas d'invention | ✅ |
| Orientation | Page `/orientation` : Terminale, Mathématiques, informatique, Licence, moyenne 14 | Formations proposées avec raisons | ✅ |
| Catalogue et tarifs | Pages `/formations`, `/tarifs` | Les formations publiées et leurs frais | ✅ |
| Préinscription par le chat | Dire « Je veux me préinscrire en … », répondre aux questions | Récapitulatif demandé, rien d'enregistré avant « Confirmer » | ✅ |
| Réservation | Après une préinscription soumise, réserver un créneau | Créneau confirmé, absent de la liste ensuite | ✅ |
| Équivalence | Déposer un relevé de notes, corriger les matières, lancer l'analyse | Rapport indicatif, décision du responsable visible | ✅ test automatique, pas d'interface front |
| Entretien | Démarrer l'entretien d'une formation, répondre à toutes les questions | Rapport de compétences à la fin | ✅ test automatique, pas d'interface front |
| Réindexation | Responsable : modifier un document publié (nouvelle version), puis demander la même information au chat | Le chat donne la nouvelle valeur, et non plus l'ancienne | ✅ |

## 4. Limites connues

- Les réponses du LLM varient d'une exécution à l'autre : les tests automatiques ne vérifient pas leur
  texte, seulement le parcours et les données.
- Le dépôt de fichiers PDF d'équivalence dépend des outils d'extraction installés sur la machine.
  Le test `test_depot_document_valide_et_correction_matiere` (SA-70) échoue sur certaines machines
  pour cette raison, indépendamment de SA-101.
- Le test `test_llm_service.py::test_succes_et_contenu_de_la_requete` échoue si `LLM_MAX_TOKENS` du
  fichier `backend/.env` n'est pas 1500 (il vaut 600 dans `.env.example`). Sans lien avec SA-101.