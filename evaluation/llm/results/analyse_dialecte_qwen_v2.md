# Analyse SA-34 - passe 1

Fichiers : FR `raw_20261204_092251.jsonl` (34 reponses, 0 echecs API ignores) ; dialecte `raw_20261204_091549.jsonl` (43 reponses, 0 echecs API ignores).

### Resultats par groupe

| Groupe | N | JSON valide | Compris (ok) | Partielle | Echec | Comportement conforme | Mots-cles OK | Fausse info | Tarif invente (q. sans reponse) | Repli sur q. claire | Latence med. (ms) | Tokens sortie med. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FR (34 q., reference) | 34 | 100% (34/34) | 100% (34/34) | 0% (0/34) | 0% (0/34) | 94% (32/34) | 93% (26/28) | 0% (0/34) | 0% (0/6) | 0% (0/28) | 8219 | 156 |
| tn_arabe | 11 | 100% (11/11) | 91% (10/11) | 9% (1/11) | 0% (0/11) | 73% (8/11) | 78% (7/9) | 0% (0/11) | 0% (0/2) | 11% (1/9) | 8305 | 158 |
| arabizi | 20 | 100% (20/20) | 100% (20/20) | 0% (0/20) | 0% (0/20) | 90% (18/20) | 81% (13/16) | 0% (0/20) | 0% (0/4) | 0% (0/16) | 7572 | 146 |
| code_switching | 12 | 100% (12/12) | 100% (12/12) | 0% (0/12) | 0% (0/12) | 100% (12/12) | 100% (11/11) | 0% (0/12) | 0% (0/1) | 0% (0/11) | 7815 | 150 |
| Dialecte (toutes) | 43 | 100% (43/43) | 98% (42/43) | 2% (1/43) | 0% (0/43) | 88% (38/43) | 86% (31/36) | 0% (0/43) | 0% (0/7) | 3% (1/36) | 7620 | 147 |

### Detection de la langue (verite terrain = champ `langue` du jeu de test)

| Langue reelle | N | Detectee correctement | Confusions (detectee -> nb) |
|---|---|---|---|
| tn_arabe | 11 | 18% (2/11) | {'arabizi': 9} |
| arabizi | 20 | 10% (2/20) | {'tn_arabe': 17, 'fr': 1} |
| code_switching | 12 | 0% (0/12) | {'arabizi': 4, 'tn_arabe': 5, 'fr': 3} |

### Comparaison appariee francais vs dialecte (mots-cles, questions avec reponse attendue)

| Langue | Paires | Les deux OK | Regression (FR ok, dialecte KO) | Gain (FR KO, dialecte ok) | Les deux KO |
|---|---|---|---|---|---|
| tn_arabe | 9 | 7 | 2 | 0 | 0 |
| arabizi | 16 | 13 | 3 | 0 | 0 |
| code_switching | 11 | 9 | 0 | 2 | 0 |
| toutes | 36 | 29 | 5 | 2 | 0 |

- Regressions (a lire en priorite) : TN-ORI-008, TN-AMB-002, TN-AMB-004, TN-AMB-005, TN-ADM-011
- Les deux KO (verifier si le controle automatique se trompe) : aucun

### Qualite du repli (proxy automatique, a affiner par l'annotation manuelle)

- Questions evaluees : 36 ; reponses jugees mauvaises (mots-cles absents) : 5
- Repli declenche : 1
- **Rappel** du repli (mauvaises reponses detectees) : 20% (1/5)
- **Precision** du repli (repli justifie par une mauvaise reponse) : 100% (1/1)
- Mauvaises reponses SANS repli (faux negatifs, cas dangereux) : 4 -> TN-ORI-008, TN-AMB-004, TN-AMB-005, TN-ADM-011
