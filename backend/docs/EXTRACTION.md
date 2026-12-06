# Extraction de texte PDF / DOCX (SA-44)

Service qui lit un PDF ou un DOCX et renvoie son texte **découpé en sections** (titres conservés),
avec un **statut qualité** et la liste des **problèmes détectés**. Il alimente le découpage et les
embeddings du RAG (SA-45). Il n'utilise ni base de données, ni réseau, ni LLM.

## Utilisation

```python
from app.services.extraction import extraire_document, StatutExtraction

r = extraire_document("/chemin/brochure.pdf")                 # chemin
r = extraire_document(octets, nom_fichier="brochure.docx")    # ou octets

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
```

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
| `arabe_a_verifier` | info | PDF contenant de l'arabe : ordre des lettres non garanti |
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

## Brancher le service (SA-41 / SA-42 / SA-45)

```python
resultat = extraire_document(chemin_fichier, nom_fichier=version.nom_fichier)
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

- **Pas d'OCR** : les scans sont signalés, pas lus (piste : Tesseract + `pdf2image`).
- **PDF en colonnes multiples** : les lignes sont lues de haut en bas sur toute la largeur, les
  colonnes peuvent donc être mélangées. Non traité.
- **Arabe dans un PDF** : l'ordre des lettres et des mots n'est pas garanti (signalé en info).
  L'arabe dans un DOCX est lu correctement.
- **Texte pivoté ou schémas** : texte fragmentaire (voir `docs/db/erd_genere.pdf`), sans alerte.
- **Police mal encodée sans marqueur `(cid:n)`** : texte absurde mais non détecté.
- **Tableaux PDF** : seulement les tableaux quadrillés. DOCX : tableaux imbriqués aplatis.
- **DOCX** : en-têtes, pieds de page, notes et zones de texte non lus ; pas de numéro de page.
- **Titres PDF** : un titre de la même taille que le corps, sans gras, n'est pas détecté.
- **Vitesse** : `pdfplumber` est lent. Si besoin, PyMuPDF est 20 à 50 fois plus rapide (licence AGPL).

## Tests

```
pytest tests/test_extraction.py        # ou : python -m unittest tests.test_extraction
```

Les fichiers de test sont générés à la volée (`python-docx`, `reportlab`) : aucun fichier à versionner.
