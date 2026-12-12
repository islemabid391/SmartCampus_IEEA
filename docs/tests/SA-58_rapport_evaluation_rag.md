# Rapport — SA-58 : tester et améliorer la recherche RAG

## 1. Périmètre
- **Jeu de test** : 44 questions (SA-57, `evaluation/rag/data/questions_rag.json`) — 30 avec réponse dans le corpus, 12 sans réponse connue, 2 ambiguës.
- **Corpus** : 3 PDF français de `backend/docs_test/` (critères d'admission IIT, mastère comptabilité ISB, master Digital Marketing ISB), indexés avec `bge-m3` (1024 dimensions) dans PostgreSQL/pgvector (cosinus, HNSW).
- **Outil** : `python -m scripts.evaluer_rag` (voir `evaluation/rag/README.md`). Date des mesures : 2026-12-10.
- **Critères** : *Source@k* = un des k premiers passages vient du bon fichier et de la bonne page ; *Contenu@k* = un des k premiers passages contient toutes les preuves attendues ; *MRR* = moyenne de 1/rang de la première bonne source.

## 2. Résultats mesurés — pertinence des passages (30 questions avec réponse)

| Découpage (cible/max/chevauchement) | Passages | Source@1 | Source@3 | Source@5 | Source@8 | Contenu@3 | Contenu@5 | MRR |
|---|---|---|---|---|---|---|---|---|
| **défaut 900/1400/200** | 20 | 73 % | 93 % | 97 % | 100 % | 80 % | 87 % | **0,84** |
| petit 500/800/100 | 30 | 73 % | 90 % | 93 % | 97 % | 67 % | 73 % | 0,83 |
| moyen 700/1100/150 | 23 | 70 % | 93 % | 93 % | 97 % | 73 % | 77 % | 0,81 |
| grand 1200/1800/250 | 17 | 70 % | 97 % | 97 % | 100 % | 80 % | 90 % | 0,82 |

Dans tous les cas, la bonne source est dans les 10 premiers passages pour 100 % des questions.

## 3. Seuil de score minimal (découpage par défaut)

| Seuil | Bonnes sources conservées | Questions sans réponse qui ne remontent plus rien |
|---|---|---|
| 0,00 | 100 % | 0 % |
| 0,40 | 100 % | 25 % |
| 0,50 | 97 % | 58 % |
| 0,55 | 87 % | 58 % |
| 0,60 | 67 % | 75 % |
| 0,70 | 10 % | 100 % |

Meilleur score des questions sans réponse : de 0,29 (hors sujet) à 0,67 (« Combien coûte le master Digital Marketing ? », sujet proche d'un vrai passage).

## 4. Conclusions
1. **Découpage : on garde 900/1400/200.** Meilleur MRR et meilleure précision que les petits passages ; le « grand » fait au mieux une question de plus sur 30 (écart non significatif) et dilue davantage les passages.
2. **Nettoyage du découpage (fait dans SA-58)** : les fragments de moins de 20 caractères sans chiffre (bruit d'OCR des pages de garde : « Master », « Professionnel en »…) ne sont plus indexés (25 → 20 passages sur le corpus).
3. **Nombre de passages** : 3 passages suffisent dans 93 % des cas, 5 dans 97 %, 8 dans 100 %. Mais le prompt est limité à 2 200 caractères d'extraits : avec des passages d'environ 900 caractères, **2 à 3 passages seulement y entrent**, quel que soit `RAG_NB_RESULTATS`. Ce plafond est désormais réglable (`RAG_MAX_CARACTERES`, défaut inchangé à 2200) ; une valeur plus haute (ex. 3600) est à tester avec `reponses` avant de la retenir.
4. **Seuil de score** : entre 0,40 et 0,50 on ne perd presque aucune bonne source (100 → 97 %) tout en retirant jusqu'à 58 % des questions sans réponse. Au-delà de 0,55 on perd trop de bonnes sources. Valeur à valider : `RAG_SCORE_MIN` entre 0,45 et 0,50 (non appliquée par défaut). **Un seuil seul ne suffit pas** : certaines questions sans réponse (tarifs) obtiennent 0,6 à 0,67 car elles parlent du bon sujet ; c'est le prompt du LLM qui doit refuser d'inventer (à vérifier avec `reponses`).
5. **Limites connues** : la date et la référence d'un document (en-tête de page) ne sont pas retrouvables car l'extraction retire les en-têtes (ADM-011) ; certaines informations sont coupées à la frontière de deux pages (FOR-002).

## 5. Qualité des réponses du LLM (qwen2.5:3b via Ollama, CPU — passages RAG seuls, sans catalogue)

### Questions d'admission (12 premières, avec réponse dans le corpus)
| Plafond d'extraits dans le prompt | Réussies | Remarques |
|---|---|---|
| 2200 caractères (défaut) | 7/12 | ADM-010 : 2 filières citées sur 5 ; ADM-007 : liste de licences inventée à la place des filières |
| 3600 caractères | 8/12 | ADM-010 réussie (5 filières) ; ADM-007 : le modèle avoue ne pas savoir au lieu d'inventer |

Échecs restants, non imputables au découpage : dépassements de délai du LLM sur CPU (ADM-001, ADM-006), ADM-011 (date : l'en-tête de page n'est pas indexé, limite connue), ADM-007 (confusion licences/filières d'un petit modèle de 3 milliards de paramètres). ADM-008 a été jugée à tort en échec par un contrôle trop strict (corrigé).

**Conclusion** : un plafond de 3600 caractères améliore les questions qui demandent plusieurs passages (ADM-010) mais allonge le temps de calcul (un dépassement de délai en plus sur CPU). Recommandé avec un LLM hébergé rapide (`RAG_MAX_CARACTERES=3600`) ; sur Ollama CPU, garder 2200 ou augmenter `LLM_TIMEOUT_SECONDES`.

### Questions sans réponse connue (8 questions : prérequis, tarifs, dates, places, directeur)
- **Aucun chiffre, date ni nom inventé** : 0 « mot interdit » sur les 8 réponses — le RAG ne fabrique pas d'information.
- **Défaut trouvé et corrigé** : le prompt système (`app/core/prompts.py`, règle 12) donnait comme seul exemple de refus « Je n'ai pas **la durée officielle** de cette formation ». Le modèle recopiait cette phrase quel que soit le sujet : 4 réponses sur 8 parlaient de « durée » alors que l'étudiant demandait les frais, le nombre de places ou le nom du directeur. L'exemple est maintenant adapté au sujet (frais de scolarité) et la règle demande que le refus porte sur ce qui a été demandé.
- Le contrôle automatique vérifie désormais que le refus parle du bon sujet (champ `sujet`) et accepte davantage de formulations de refus.

### Mesure après correction
À relancer et à reporter ici :
```
docker compose exec backend python -m scripts.evaluer_rag reponses --ids PRE-003,TAR-001,TAR-002,TAR-003,TAR-004,SRC-001,SRC-002,SRC-005
```
