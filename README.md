# SmartCampus AI

Plateforme agentique d'orientation universitaire (IIT / ISB).

## Stack
- Backend : FastAPI (Python)
- Frontend : Next.js (React, TypeScript, Tailwind)
- Base de donnÃ©es : PostgreSQL (Ã  venir)

## Structure
- backend/ : API FastAPI
- frontend/ : application Next.js
- database/ : schÃ©ma et migrations
- docs/ : architecture et documentation

## Base de donnÃ©es et Migrations
Pour initialiser la base de donnÃ©es et appliquer toutes les migrations (les 22 tables) :
```bash
docker compose up -d
cd backend
python -m alembic upgrade head      # CrÃ©e et applique les 22 tables + alembic_version
python -m pytest tests/test_schema.py
```

## Lancement avec Docker (recommandÃ©)
1. Copier backend/.env.example en backend/.env
2. Copier frontend/.env.example en frontend/.env.local
3. Depuis la racine : docker compose up --build

## DonnÃ©es de dÃ©monstration (fictives)
cd backend
python -m scripts.seed          # idempotent, relanÃ§able sans doublons

Comptes de dÃ©mo (dÃ©veloppement uniquement) :
| Email | RÃ´le |
|---|---|
| responsable.iit@smartcampus.local | responsable IIT |
| responsable.isb@smartcampus.local | responsable ISB |
| candidat.demo@smartcampus.local | candidat |

Mot de passe par dÃ©faut : voir DEFAULT_DEMO_PASSWORD dans backend/scripts/seed.py.
Pour le changer (PowerShell) : $env:SEED_DEMO_PASSWORD="votre_valeur"; python -m scripts.seed

Cas de test inclus : le Master ISB est en `brouillon` et un tarif ISB 2025-2026 est expirÃ©,
pour vÃ©rifier que les API ne servent que les informations publiÃ©es et valides.

## Lancement sans Docker
Backend :
  cd backend
  python -m venv .venv
  .venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  copy .env.example .env
  fastapi dev app/main.py

Frontend (dans un autre terminal) :
  cd frontend
  npm install
  copy .env.example .env.local
  npm run dev

## URLs
- Application : http://localhost:3000
- Documentation de l'API : http://localhost:8000/docs

## Comment ajouter une fonctionnalitÃ©
Backend :
- CrÃ©er un fichier dans backend/app/api/v1/endpoints/ (copier health.py)
- Le dÃ©clarer dans backend/app/api/v1/router.py
- SchÃ©mas dans app/schemas/, logique dans app/services/, modÃ¨les dans app/models/
- Ajouter un test dans backend/tests/
Frontend :
- Nouvelle page : frontend/src/app/nom-page/page.tsx
- Composants dans frontend/src/components/
- Appels API avec apiFetch de frontend/src/lib/api.ts

## Conventions Git
- Une story = une branche : feature/SA-X-nom-court
- Commits : "SA-X: description"
- Toujours une Pull Request, jamais de push direct sur main
- Ne jamais commiter .env, .venv ou node_modules

## Sessions visiteurs (conversation sans compte)

Un visiteur peut discuter sans crÃ©er de compte : une session temporaire est crÃ©Ã©e automatiquement.

| RÃ©glage (`backend/.env`) | DÃ©faut | RÃ´le |
|---|---|---|
| `SESSION_TTL_MINUTES` | 120 | durÃ©e de validitÃ© d'une session |
| `SESSION_MAX_MESSAGES` | 50 | messages visiteur max par session |
| `SESSION_MAX_CONVERSATIONS` | 3 | conversations max par session |

Endpoints :
| MÃ©thode | Route | RÃ´le |
|---|---|---|
| POST | `/api/v1/sessions` | crÃ©e une session et renvoie le token (affichÃ© une seule fois) |
| GET | `/api/v1/sessions/me` | Ã©tat de la session : temps, messages et conversations restants |
| DELETE | `/api/v1/sessions/me` | termine la session |

Le token est envoyÃ© dans l'en-tÃªte `X-Session-Token`. Seul son hash SHA-256 est stockÃ© en base.
Pour protÃ©ger une route : `session = Depends(get_current_session)` (401 si absente ou expirÃ©e).
Pour limiter l'usage : `verifier_quota_messages(db, session)` ou `verifier_quota_conversations(db, session)` (429 si la limite est atteinte), dans `app/services/quota_service.py`.

Expiration : une session dÃ©passÃ©e passe Ã  `expiree` dÃ¨s sa prochaine utilisation. La purge supprime
les sessions expirÃ©es depuis plus de 7 jours avec leurs conversations et messages :

    cd backend
    python -m scripts.purge_sessions     # Ã  planifier rÃ©guliÃ¨rement

Frontend : `frontend/src/lib/session.ts` (`ensureSession`, `sessionFetch`, `endSession`) crÃ©e,
rÃ©utilise et renouvelle la session ; le token est gardÃ© dans le `localStorage` du navigateur.

Tests : `python -m pytest tests/test_session_service.py tests/test_session_deps.py tests/test_sessions_api.py tests/test_quota_service.py tests/test_session_purge.py`


## MÃ©moire temporaire des conversations

L'agent IA garde le contexte d'une conversation sans redemander les mÃªmes informations.
Tout est temporaire et limitÃ© :

| RÃ©glage (`backend/.env`) | DÃ©faut | RÃ´le |
|---|---|---|
| `MEMOIRE_TTL_MINUTES` | 60 | durÃ©e de vie d'un message (jamais au-delÃ  de la session) |
| `MEMOIRE_MAX_MESSAGES_STOCKES` | 100 | messages gardÃ©s par conversation (les plus anciens sont supprimÃ©s) |
| `MEMOIRE_FENETRE_MESSAGES` | 10 | derniers messages donnÃ©s Ã  l'IA comme contexte |
| `MEMOIRE_MAX_CARACTERES` | 2000 | taille maximale d'un message conservÃ© |

Deux niveaux de mÃ©moire :
- **Messages** (table `message`) : `ajouter_message(...)` les enregistre avec une date d'expiration ;
  `get_historique(...)` retourne les derniers non expirÃ©s, et `historique_pour_llm(...)` les met au
  format `[{"role": ..., "content": ...}]` attendu par un LLM.
- **Informations utiles** (colonne `conversation.memoire`) : niveau, section du bac, moyenne, matiÃ¨res
  prÃ©fÃ©rÃ©es, centres d'intÃ©rÃªt, objectif, contraintes. `mettre_a_jour_memoire(...)` fusionne les
  nouvelles informations (champs et tailles contrÃ´lÃ©s) et `infos_manquantes(...)` indique ce que
  l'agent peut encore demander. Ces informations disparaissent avec la session.

Le code est dans `backend/app/services/memoire_service.py`. Endpoints (en-tÃªte `X-Session-Token`) :
| MÃ©thode | Route | RÃ´le |
|---|---|---|
| POST | `/api/v1/conversations` | ouvre une conversation (429 si limite atteinte) |
| POST cd D:\Projet_IA\SmartCampus_IEEA
$utf8 = New-Object System.Text.UTF8Encoding $false
$c = Get-Content README.md -Raw
$c = $c.Replace('python -m pytest tests/test_schema.py', ('python -m pytest tests/test_schema.py' + "`n" + '```'))
[IO.File]::WriteAllText("$PWD\README.md", $c, $utf8)
Select-String -Path README.md -Pattern '^```'| `/api/v1/conversations/{id}/messages` | enregistre un message du visiteur |
| GET | `/api/v1/conversations/{id}/messages` | derniers messages non expirÃ©s |
| GET | `/api/v1/conversations/{id}/memoire` | informations retenues et informations manquantes |
| DELETE | `/api/v1/conversations/{id}/memoire` | droit Ã  l'oubli : efface messages et informations |

Une conversation n'est accessible que par sa propre session (404 sinon).
La purge (`python -m scripts.purge_sessions`) supprime aussi les messages expirÃ©s.
Frontend : `frontend/src/lib/conversation.ts` (`ensureConversation`, `sendMessage`, `getMessages`,
`getMemoire`, `forgetConversation`).

## Historique des documents (SA-48)

Chaque ajout, modification ou suppression d'un document ou d'une version est enregistré
automatiquement dans la table `historique_document` par des triggers PostgreSQL (migration
`e1a4c7b93d52`), quelle que soit l'origine du changement (API, script, SQL direct).
Pour un document publié, les mêmes triggers créent la tâche de synchronisation
(`tache_synchronisation`) : pas de doublon tant que la tâche précédente n'est pas traitée.

- Consulter l'historique : `GET /api/v1/documents/{id}/historique` (responsables)
- Les triggers lisent l'auteur dans `app.utilisateur_id`, renseigné par `document_service._signer`
- L'historique survit à la suppression définitive d'un document (pas de clé étrangère)
- Tests : `python -m pytest tests/test_historique_documents.py tests/test_documents_api.py`


## Traitement automatique en arrière-plan (SA-49)

Un worker (thread du serveur) traite seul les tâches de `tache_synchronisation` créées par SA-48 :
extraction → passages → embeddings → mise à jour de la base vectorielle (SA-45/46).
Il est **désactivé par défaut** ; pour l'activer, mettre `SYNC_AUTO_ACTIVE=true` dans `backend/.env`
(Ollama et le modèle `bge-m3` doivent alors tourner).

- Statuts suivis pour chaque tâche : `en_attente` → `en_cours` → `termine` ou `echec`
- Prise d'une tâche atomique (`UPDATE … RETURNING`) : plusieurs workers ne traitent jamais la même
- Tâche restée `en_cours` plus de `SYNC_DELAI_BLOCAGE_SECONDES` (serveur arrêté) : remise en `echec`, puis retentée
- Suivi (responsables) : `GET /api/v1/synchronisation/etat` et `GET /api/v1/synchronisation/taches?statut=echec`
- Sans serveur : `python -m scripts.run_sync` (un passage) ou `python -m scripts.run_sync --boucle`
- Tests : `python -m pytest tests/test_synchronisation_auto.py tests/test_recherche.py`


### Modifications, suppressions et erreurs (SA-50)

- **Modification** : les passages de la version courante sont recalculés puis ceux des anciennes versions supprimés ; un échec garde les anciens passages (l'index n'est jamais vidé par une panne).
- **Suppression / retrait** : tous les passages du document sont supprimés. Un document retiré avant le traitement de sa tâche n'est jamais indexé.
- **Erreurs** : le worker retente un échec après `SYNC_DELAI_REPRISE_SECONDES` (30 s par défaut, doublé à chaque échec), jusqu'à `INDEXATION_MAX_TENTATIVES`.
- **Relance manuelle** (responsables) : `POST /api/v1/synchronisation/taches/{id}/relancer` ou `POST /api/v1/synchronisation/relancer-echecs`. La même tâche repasse `en_attente` (compteur remis à zéro).
- **Pas de doublons** : la relance réutilise la ligne existante, est refusée (409) si une autre tâche attend déjà pour le document, et les passages sont remplacés (contrainte unique `version_id, ordre`), jamais ajoutés.


## Préinscription du candidat : brouillon et soumission (SA-74)

API réservée aux candidats connectés (`Authorization: Bearer …`), sur la table `preinscription` (un dossier par candidat et par formation).
Les brouillons créés par l'agent (SA-63, confirmation dans le chat) apparaissent ici et peuvent être complétés.

| Méthode | Route | Rôle |
|---|---|---|
| `POST` | `/api/v1/me/preinscriptions` | crée un brouillon (`formation_id` + informations déjà connues) ; 409 si un dossier existe déjà pour cette formation |
| `GET` | `/api/v1/me/preinscriptions` / `/{id}` | liste / détail (avec `champs_manquants`) |
| `PUT` | `/api/v1/me/preinscriptions/{id}` | sauvegarde le brouillon (mise à jour partielle ; `null` efface un champ) |
| `POST` | `/api/v1/me/preinscriptions/{id}/soumettre` | soumet : `{"consentement": true}` obligatoire, 422 + liste `champs_manquants` si le dossier est incomplet |
| `DELETE` | `/api/v1/me/preinscriptions/{id}` | abandonne un brouillon |

- Champs obligatoires à la soumission : téléphone (repris du profil par défaut), date de naissance, nationalité, niveau d'études, diplôme obtenu, établissement d'origine, année d'obtention, moyenne. Facultatifs : ville, motivation.
- Contrôles : moyenne de 0 à 20, année d'obtention entre 1980 et l'an prochain, âge de 14 à 80 ans, téléphone valide, niveau parmi `bac, bac+1, bac+2, licence, master, autre`.
- Une demande soumise n'est plus modifiable ni supprimable ; un candidat ne voit jamais le dossier d'un autre (404).
- Migration : `alembic upgrade head`. Tests : `python -m pytest tests/test_mes_preinscriptions.py`.

## Rendez-vous : créneaux, réservation et confirmation (SA-75)

Le responsable d'un établissement publie des créneaux ; le candidat qui a **soumis** sa préinscription réserve
un créneau libre ; le responsable confirme. Un créneau déjà réservé est bloqué automatiquement.

| Qui | Route | Rôle |
|---|---|---|
| Responsable | `POST /api/v1/responsable/creneaux` | Enregistrer un créneau disponible (futur, 10 min à 4 h, sans chevauchement) |
| Responsable | `GET /api/v1/responsable/creneaux` | Lister ses créneaux (`reserve` = true/false) |
| Responsable | `DELETE /api/v1/responsable/creneaux/{id}` | Supprimer un créneau libre (409 s'il est réservé) |
| Candidat | `GET /api/v1/me/rendez-vous/creneaux?preinscription_id=` | Consulter les créneaux libres de l'établissement de la formation |
| Candidat | `POST /api/v1/me/rendez-vous` | Réserver (`preinscription_id`, `creneau_id`) → statut `propose` ; 409 si déjà pris |
| Candidat | `GET /api/v1/me/rendez-vous` | Lister ses rendez-vous |
| Responsable | `GET /api/v1/responsable/rendez-vous?statut=` | Lister les rendez-vous reçus |
| Responsable | `POST /api/v1/responsable/rendez-vous/{id}/confirmer` | Confirmer (`propose` → `confirme`) |
| Les deux | `POST .../rendez-vous/{id}/annuler` | Annuler ; le créneau redevient libre |

Anti double réservation : verrou de ligne pendant la réservation, plus un index unique partiel en base
(`uq_rendez_vous_creneau_actif`) qui garantit qu'un créneau n'a jamais deux rendez-vous actifs.

Migration : `docker compose exec backend python -m alembic upgrade head`
Tests : `docker compose exec backend python -m pytest tests/test_rendez_vous.py -q`

## L'agent accompagne la préinscription et le rendez-vous (SA-76)

L'agent ne modifie **jamais** le dossier du candidat. Il suit le cycle *préparer → récapitulatif → confirmer* :

1. **Préparer** : les outils `preparer_preinscription` et `preparer_rendez_vous` (niveau 2, « préparation seulement »)
   retiennent ce que dit le candidat dans une action en attente (table `action_agent`), valident chaque information
   et posent **une seule question** à la fois. Pour le rendez-vous, ils proposent des créneaux numérotés.
2. **Récapitulatif** : quand tout est complet, l'action passe en `a_confirmer` (10 minutes). La réponse du chat
   contient `action_en_attente` (identifiant et routes de confirmation/annulation) pour afficher les boutons.
3. **Confirmer** : seul le candidat peut écrire dans son dossier, avec son consentement explicite.

| Route (candidat) | Rôle |
|---|---|
| `GET /api/v1/me/actions/{id}` | État et récapitulatif |
| `POST /api/v1/me/actions/{id}/confirmer` avec `{"consentement": true}` | Soumet la préinscription ou réserve le créneau (idempotent) |
| `POST /api/v1/me/actions/{id}/annuler` | Abandonne la démarche, rien n'est enregistré |

Sécurité : identité issue du compte authentifié (jamais du LLM), propriétaire/statut/expiration revérifiés à la
confirmation, créneau revérifié (409 s'il vient d'être pris : le candidat en choisit un autre), journal d'audit.
Tant qu'une démarche est en cours, les réponses courtes (« 14.5 », « le 2 ») restent dans le workflow d'admission ;
une vraie question sur un programme interrompt la démarche sans l'annuler.

Migration : `docker compose exec backend python -m alembic upgrade head`
Tests : `docker compose exec backend python -m pytest tests/test_demarches_agent.py -q`
