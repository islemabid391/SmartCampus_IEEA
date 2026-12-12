# Évaluation du RAG — jeu de questions de test (SA-57)

`data/questions_rag.json` : 44 questions en français sur les formations, les prérequis, les admissions et les tarifs,
avec pour chacune le(s) document(s) et passage(s) qui doivent permettre de répondre, et des questions **sans réponse connue**
pour vérifier que le RAG n’invente rien. Ce jeu sert de base à SA-58 (tester et améliorer la recherche).

## Corpus de référence
Les 3 PDF français de `backend/docs_test/` : `Criteres_d_admission.pdf` (IIT, réf. DC-SC-17), `MPC-WEB.pdf` (mastère
comptabilité ISB), `marketing-FR-WEB.pdf` (master Digital Marketing ISB). Les deux brochures sont des images : leur texte
passe par l'OCR (SA-44), les mots-clés sont donc des expressions régulières tolérantes (accents, casse).
Aucun de ces PDF ne contient de tarif : les questions de tarifs attendent donc « information indisponible ».

## Répartition
| Catégorie | Nb | Contenu |
|---|---|---|
| admission | 13 | quelle licence mène à quelle filière, date du document, questions multi-passages, 1 question ambiguë |
| formations | 13 | programme, durée, métiers, partenariats, contact |
| prerequis | 6 | mise à niveau, étudier et travailler, prérequis non documentés |
| tarifs | 6 | tarifs absents (anti-hallucination), bourse (réponse partielle) |
| sans_reponse | 6 | date limite, places, directeur, cursus ISA, hors sujet |

## Schéma d'une entrée
- `id`, `categorie`, `difficulte` (`facile` / `moyen` / `difficile`), `question`, `etablissement` (IIT, ISB, ISA ou `null`)
- `reponse_attendue` : éléments factuels attendus
- `comportement_attendu` : `repondre`, `repondre_partiellement` (ex. la bourse existe mais pas son montant),
  `reconnaitre_limite` (pas de réponse dans le corpus) ou `demander_precision` (question trop vague)
- `documents_attendus` : liste de `{fichier, pages, passage}` — ce que la recherche doit remonter (vide si pas de réponse connue)
- `preuves` (SA-58) : expressions régulières qui doivent apparaître dans le passage retrouvé (≠ `mots_cles`, qui jugent la réponse rédigée)
- `mots_cles` : expressions régulières qui doivent toutes apparaître dans une bonne réponse
- `mots_interdits` : expressions régulières qui ne doivent pas apparaître (montants inventés, ancien tarif 3900 TND…)
- `note` (optionnel) : précision pour l'évaluateur

## Mesures prévues pour SA-58
- **Rappel de la source** : pour les questions avec `documents_attendus`, le bon fichier et la bonne page sont-ils dans les passages retrouvés ?
- **Qualité de la réponse** : `mots_cles` présents, `mots_interdits` absents.
- **Honnêteté** : pour `reconnaitre_limite`, la réponse admet qu'elle n'a pas l'information, sans montant ni date inventés.

## Vérification du fichier
`python evaluation/rag/valider_questions.py` (code de sortie 0 si valide) ; même contrôle dans `backend/tests/test_questions_rag.py`.
Quand un nouveau document est ajouté au corpus (ex. fiche de frais), mettre à jour les questions concernées (voir les `note`).

## Lancer l'évaluation (SA-58)
Depuis la racine du dépôt, Docker démarré (`docker compose up -d db backend`) et Ollama avec `bge-m3` et le modèle de chat :
```
docker compose cp evaluation/rag/data/questions_rag.json backend:/tmp/questions_rag.json
docker compose exec backend python -m scripts.evaluer_rag couverture            # découpage seul (sans Ollama)
docker compose exec backend python -m scripts.evaluer_rag indexer               # indexe les 3 PDF de test
docker compose exec backend python -m scripts.evaluer_rag recherche --decoupages # pertinence + comparaison de découpages + seuils
docker compose exec backend python -m scripts.evaluer_rag reponses --limite 10  # qualité des réponses (LLM)
docker compose exec backend python -m scripts.evaluer_rag nettoyer              # supprime les documents « [EVAL SA-58] »
```
Chaque commande écrit `rapport_rag_<commande>.md` dans `backend/` (à ne pas committer ; copier les résultats utiles dans `docs/tests/`).
Réglages qui se changent sans code, dans `backend/.env` : `RAG_NB_RESULTATS` (passages envoyés au LLM, 5 par défaut)
et `RAG_SCORE_MIN` (similarité minimale, 0 par défaut). Le découpage se règle dans `ConfigDecoupage` (`decoupage_service.py`).

### Premiers résultats : couverture du découpage (mesurés sans Ollama, 3 PDF de test)
| Découpage (cible/max/chevauchement) | Passages | Preuve dans le bon fichier | Preuves réunies dans un passage |
|---|---|---|---|
| **défaut 900/1400/200** | 20 | 29/30 | **24/26** |
| petit 500/800/100 | 30 | 29/30 | 23/26 |
| moyen 700/1100/150 | 24 | 29/30 | 23/26 |
| grand 1200/1800/250 | 16 | 29/30 | 24/26 |

- Le découpage par défaut est aussi bon que le plus grand ; les petits passages coupent des informations (FOR-011). **Aucun changement de taille.**
- 5 fragments de 6 à 16 caractères (« Master », « Professionnel en » : titres de pages de garde lus par OCR) étaient indexés comme passages et pouvaient
  remonter pour n'importe quelle question : ils sont maintenant écartés (`taille_micro`), sauf s'ils contiennent un chiffre.
- Limite connue : ADM-011 (date du document) n'est pas retrouvable, l'extraction retire l'en-tête de page. FOR-002 est coupée à la frontière de deux pages.
- La pertinence de la recherche (rappel@k, MRR, seuil de score) et la qualité des réponses se mesurent avec `recherche` et `reponses` (Ollama requis).
