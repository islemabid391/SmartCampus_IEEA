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
