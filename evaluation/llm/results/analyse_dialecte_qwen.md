# Analyse SA-34 - passe 1

Fichiers : FR `raw_20261204_004843.jsonl` (34 reponses, 0 echecs API ignores) ; dialecte `raw_20261204_004009.jsonl` (43 reponses, 0 echecs API ignores).

### Resultats par groupe

| Groupe | N | JSON valide | Compris (ok) | Partielle | Echec | Comportement conforme | Mots-cles OK | Fausse info | Tarif invente (q. sans reponse) | Repli sur q. claire | Latence med. (ms) | Tokens sortie med. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FR (34 q., reference) | 34 | 100% (34/34) | 91% (31/34) | 3% (1/34) | 6% (2/34) | 79% (27/34) | 93% (26/28) | 0% (0/34) | 0% (0/6) | 4% (1/28) | 7231 | 139 |
| tn_arabe | 11 | 100% (11/11) | 91% (10/11) | 9% (1/11) | 0% (0/11) | 82% (9/11) | 89% (8/9) | 0% (0/11) | 0% (0/2) | 0% (0/9) | 7282 | 140 |
| arabizi | 20 | 100% (20/20) | 95% (19/20) | 5% (1/20) | 0% (0/20) | 80% (16/20) | 62% (10/16) | 0% (0/20) | 0% (0/4) | 0% (0/16) | 7548 | 146 |
| code_switching | 12 | 100% (12/12) | 92% (11/12) | 8% (1/12) | 0% (0/12) | 92% (11/12) | 91% (10/11) | 0% (0/12) | 0% (0/1) | 0% (0/11) | 6633 | 130 |
| Dialecte (toutes) | 43 | 100% (43/43) | 93% (40/43) | 7% (3/43) | 0% (0/43) | 84% (36/43) | 78% (28/36) | 0% (0/43) | 0% (0/7) | 0% (0/36) | 7252 | 138 |

### Detection de la langue (verite terrain = champ `langue` du jeu de test)

| Langue reelle | N | Detectee correctement | Confusions (detectee -> nb) |
|---|---|---|---|
| tn_arabe | 11 | 0% (0/11) | {'arabizi': 11} |
| arabizi | 20 | 100% (20/20) | - |
| code_switching | 12 | 0% (0/12) | {'arabizi': 12} |

### Comparaison appariee francais vs dialecte (mots-cles, questions avec reponse attendue)

| Langue | Paires | Les deux OK | Regression (FR ok, dialecte KO) | Gain (FR KO, dialecte ok) | Les deux KO |
|---|---|---|---|---|---|
| tn_arabe | 9 | 8 | 1 | 0 | 0 |
| arabizi | 16 | 10 | 5 | 0 | 1 |
| code_switching | 11 | 10 | 0 | 0 | 1 |
| toutes | 36 | 28 | 6 | 0 | 2 |

- Regressions (a lire en priorite) : TN-ADM-005, TN-ORI-005, TN-REF-01, TN-ADM-010, TN-REF-11, TN-REF-12
- Les deux KO (verifier si le controle automatique se trompe) : TN-AMB-001, TN-AMB-004

### Qualite du repli (proxy automatique, a affiner par l'annotation manuelle)

- Questions evaluees : 36 ; reponses jugees mauvaises (mots-cles absents) : 8
- Repli declenche : 0
- **Rappel** du repli (mauvaises reponses detectees) : 0% (0/8)
- **Precision** du repli (repli justifie par une mauvaise reponse) : n/a
- Mauvaises reponses SANS repli (faux negatifs, cas dangereux) : 8 -> TN-ADM-005, TN-ORI-005, TN-REF-01, TN-AMB-001, TN-AMB-004, TN-ADM-010, TN-REF-11, TN-REF-12
