# Extraction de texte PDF / DOCX / TXT (SA-44)

Service qui lit un PDF, un DOCX ou un TXT et renvoie son texte **découpé en sections** (titres conservés),
avec un **statut qualité** et la liste des **problèmes détectés**. Il alimente le découpage et les
embeddings du RAG (SA-45). Il n'utilise ni base de données, ni réseau, ni LLM.

## Utilisation

```python
from app.services.extraction import extraire_document, extraire_version, StatutExtraction

r = extraire_document("/chemin/brochure.pdf")                 # chemin
r = extraire_document(octets, nom_fichier="brochure.docx")    # ou octets
r = extraire_version(version)                                 # VersionDocument importée (SA-41/42)

r.statut            # ok | partiel | echec
r.score_qualite     # 0.0 à 1.0
r.sections          # liste de Section(titre, niveau, chemin, texte, page_debut, page_fin)
r.avertissements    # liste d'Avertissement(code, message, severite, pages)
r.empreinte_sha256  # même valeur que VersionDocument.empreinte
r.to_dict()         # JSON-sérialisable
```

Un document problématique **ne lève jamais d'exception** : il est signalé dans `statut` et
`avertissements`. Seule une erreur d'accès au fichier (introuvable, droits) remonte (`OSError`).
Le format est détecté d'après le **contenu**, pas l'extension.

Test manuel sur vos fichiers (depuis `backend/`) :

```
python -m scripts.extraire_document brochure.pdf --texte
python -m scripts.extraire_document ./dossier_documents/        # audit d'un dossier
python -m scripts.extraire_document --version-id 3              # document importé (SA-41/42)
```

Dans PowerShell, tapez d'abord `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`,
sinon les accents et l'arabe s'affichent mal (le texte extrait, lui, est correct).

## Statuts et avertissements

| Statut | Signification |
|---|---|
| `ok` | texte complet et exploitable |
| `partiel` | exploitable, mais au moins une **alerte** (pages manquantes, zones non lues...) |
| `echec` | rien d'exploitable : `sections` est vide |

| Code | Sévérité | Cause |
|---|---|---|
| `fichier_corrompu` | alerte (échec) | fichier illisible ou invalide |
| `fichier_chiffre` | alerte (échec) | protégé par mot de passe |
| `format_non_supporte` | alerte (échec) | ni PDF ni DOCX (dont l'ancien `.doc`) |
| `fichier_vide` | alerte (échec) | 0 octet, page blanche ou moins de 30 caractères |
| `fichier_trop_volumineux` | alerte (échec) | plus de 25 Mo |
| `scan_sans_texte` | alerte (échec) | PDF fait d'images : **OCR nécessaire** |
| `pages_sans_texte` | alerte | certaines pages sont des images (pages listées) |
| `texte_illisible` | alerte | polices ou encodage défectueux (pages listées) |
| `elements_non_extraits` | alerte | DOCX : zones de texte (cadres) non lues |
| `extraction_tronquee` | alerte | plus de 300 pages : seules les premières sont lues |
| `structure_absente` | info | aucun titre détecté |
| `arabe_a_verifier` | info | PDF contenant de l'arabe : ordre remis à l'endroit, vérifier un échantillon |
| `ocr_utilise` | info | pages lues par OCR : vérifier les chiffres |
| `ocr_faible_confiance` | alerte | OCR à moins de 60 % de confiance moyenne |
| `ocr_indisponible` | alerte | pages images mais Tesseract absent |
| `ocr_langue_manquante` | alerte | une langue OCR demandée n'est pas installée |
| `lignes_recuperees` | info | lignes oubliées par Tesseract, relues une par une |
| `fichier_introuvable` | alerte (échec) | `extraire_version` : fichier absent du stockage |
| `empreinte_differente` | alerte | `extraire_version` : fichier modifié depuis l'import |
| `erreur_inattendue` | alerte (échec) | bug : consulter les journaux |

Seules les **alertes** font passer le statut à `partiel`. Les seuils sont dans `ConfigExtraction`.

## Comment sont trouvés les titres

- **DOCX** : styles `Heading n` / `Titre n`, style `Title`, ou niveau hiérarchique (plan) Word.
  Sans aucun style de titre, repli sur les paragraphes courts en gras ou de plus grande taille.
- **PDF** : taille de police comparée à celle du corps du texte (la plus fréquente). Une ligne
  nettement plus grande (x1,15) ou courte et entièrement en gras est un titre ; les niveaux
  (jusqu'à 4) se déduisent des tailles. Les titres sur plusieurs lignes sont fusionnés.
- Le `chemin` donne le fil d'Ariane (`["Licences", "Génie logiciel", "Débouchés"]`) : à ajouter
  devant chaque chunk (SA-45) pour contextualiser l'embedding et citer la source.

Nettoyage : en-têtes / pieds de page répétés et numéros de page retirés (PDF), mots coupés par un
tiret recollés, ligatures (« ﬁ ») et formes de présentation arabes normalisées, puces et listes
conservées (`- `), tableaux écrits en lignes `a | b | c`.

## Ordre de lecture, arabe et OCR

- **Colonnes** (`colonnes.py`) : un couloir vertical vide sépare les colonnes ; chaque colonne
  est lue entièrement avant la suivante (de droite à gauche pour une page en arabe). Un titre ou
  un pied de page sur toute la largeur reste à sa place. Un **tableau sans traits** n'est pas
  pris pour des colonnes (une colonne de montants est étroite) : chaque montant reste sur la
  ligne de son libellé. Même traitement pour les pages lues par OCR.
- **Arabe dans un PDF texte** : pdfplumber donne les lettres de gauche à droite (à l'envers) ;
  elles sont remises dans le sens de lecture, sans retourner les ligatures (لا), et une ligne
  française reste intacte.
- **Police mal encodée** : des symboles comme « ¿ Ý ‹ ƒ » (police arabe à codage maison) sont
  comptés comme illisibles, même sans marqueur `(cid:n)` : la page passe alors par l'OCR.
- **OCR** (Tesseract, installé dans le `Dockerfile`) : seulement pour les pages images ou
  illisibles, à 300 dpi, langues `fra+ara+eng`. **L'ordre compte** : avec `fra+eng+ara`,
  des mots arabes étaient lus en lettres latines (« drole VI »).
- **Filet de sécurité** : Tesseract oublie parfois une ligne entière sans prévenir (constaté sur
  une ligne de tarif). Les zones encrées qu'aucun mot ne couvre sont relues une par une et
  remises à leur place (avertissement `lignes_recuperees`).
- **Titres** : un titre sans texte ni sous-titre devient une section (son texte = le titre) ;
  auparavant il était perdu (cas d'une ligne OCR prise pour un titre).

## Brancher le service (SA-41 / SA-42 / SA-45)

```python
resultat = extraire_version(version)          # relit le fichier stocké et vérifie l'empreinte
if resultat.statut == StatutExtraction.ECHEC:
    tache.statut = "echec"
    tache.message_erreur = resultat.avertissements[0].message
else:
    for s in resultat.sections:
        ...  # SA-45 : découper s.texte, préfixer par " > ".join(s.chemin)
```

À décider en équipe : où conserver les alertes d'un document `partiel` (aucune colonne ne s'y prête
aujourd'hui ; piste : colonne JSONB `rapport_extraction` sur `version_document`), et ajouter une
colonne `titre_section` à `chunk_document` pour garder le chemin de chaque passage.

L'extraction est synchrone et prend environ **0,1 s par page** : l'appeler depuis un endpoint
`def` FastAPI (exécuté dans un thread) ou une tâche de fond, pas dans une coroutine `async def`.

## Limites connues

- **OCR** : le texte lu peut contenir des erreurs (chiffres surtout) ; une page dont l'image
  couvre moins de 40 % de la surface n'est pas lue par OCR. Environ 1 à 3 s par page scannée.
- **Mises en page complexes** (encadrés, texte autour d'images) : seules les colonnes nettes
  sont détectées ; ailleurs, l'ordre de Tesseract ou de haut en bas est gardé.
- **Arabe dans un PDF** produit sans ordre visuel (rare, ex. reportlab) : il serait retourné à
  tort ; d'où l'avertissement `arabe_a_verifier`.
- **Texte pivoté ou schémas** : texte fragmentaire (voir `docs/db/erd_genere.pdf`), sans alerte.
- **Tableaux PDF** : seulement les tableaux quadrillés. DOCX : tableaux imbriqués aplatis.
- **DOCX** : en-têtes, pieds de page, notes et zones de texte non lus ; pas de numéro de page.
- **Titres PDF** : un titre de la même taille que le corps, sans gras, n'est pas détecté.
- **Vitesse** : `pdfplumber` est lent. Si besoin, PyMuPDF est 20 à 50 fois plus rapide (licence AGPL).

## Tests

```
pytest tests/test_extraction.py        # ou : python -m unittest tests.test_extraction
```

Les fichiers de test sont générés à la volée (`python-docx`, `reportlab`) : aucun fichier à versionner.
Les tests d'OCR ne sont pas sautés : si Tesseract (fra, ara, eng), la police DejaVu ou l'écriture
arabe (`libfribidi0`) manquent dans l'image Docker, ils échouent avec un message qui dit quoi installer.