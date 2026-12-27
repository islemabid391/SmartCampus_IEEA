# Smart Campus : guide de démarrage de la version pilote (SA-102)

Ce guide permet de lancer l'application sur un PC Windows et de présenter ses principales
fonctionnalités en une dizaine de minutes. Les commandes sont à taper dans **PowerShell**.

## 1. Ce qu'il faut avoir installé

| Outil | Pourquoi | Vérification |
|-------|----------|--------------|
| Docker Desktop (démarré) | base de données et API | `docker --version` |
| Ollama | modèles d'IA locaux | `ollama list` |
| Node.js 22 | interface web | `node --version` |

Modèles Ollama nécessaires (une seule fois) :

```powershell
ollama pull qwen2.5:3b
ollama pull bge-m3
```

## 2. Première installation (une seule fois)

```powershell
cd D:\SmartCampus_clone
copy .env.example .env
```

Ouvre `.env` et remplace les valeurs `change_me_...` (mots de passe, `JWT_SECRET_KEY`). Le fichier
`.env` n'est jamais commité. La liste de tous les paramètres, commentés, est dans `.env.example`.

Puis, pour installer l'interface :

```powershell
cd frontend
npm install
cd ..
```

## 3. Démarrer les services

```powershell
cd D:\SmartCampus_clone
docker compose up -d
docker compose exec backend alembic upgrade head
docker compose exec backend python -m scripts.preparer_pilote
```

- La 2ᵉ commande crée ou met à jour les tables de la base.
- La 3ᵉ charge les données de démonstration (voir section 4). Elle peut être relancée sans risque :
  rien n'est dupliqué.

Interface web, dans un second terminal PowerShell (laisser la fenêtre ouverte) :

```powershell
cd D:\SmartCampus_clone\frontend
npm run dev
```

Lis le port affiché (`Local: http://localhost:3000`, ou 3002 si le 3000 est pris) et ouvre-le.

| Service | Adresse |
|---------|---------|
| Application | http://localhost:3000 (ou 3002) |
| Documentation de l'API | http://localhost:8000/docs |
| État de l'API | http://localhost:8000/api/v1/health |
| pgAdmin (base de données) | http://localhost:5050 |

## 4. Données de démonstration

Le script `scripts.preparer_pilote` charge :

- **le catalogue fictif** : 2 établissements (IIT, ISB), 5 formations dont 4 publiées
  (Licence en Informatique 4800 TND, Cycle ingénieur 6500, Cycle préparatoire 5200,
  Licence Business 4200), avec conditions d'admission et tarifs ;
  le Master ISB est en brouillon exprès, pour montrer que seules les informations publiées sont servies ;
- **3 comptes de démo** ;
- **la banque de questions de l'entretien** (16 questions, 8 critères) ;
- **des créneaux de rendez-vous** : 5 par jour pendant 5 jours ouvrés, pour chaque responsable.

| Compte | Rôle | Mot de passe |
|--------|------|--------------|
| `candidat.demo@smartcampus.local` | candidat | `DemoSmartCampus2026!` |
| `responsable.iit@smartcampus.local` | responsable IIT | idem |
| `responsable.isb@smartcampus.local` | responsable ISB | idem |

Pour changer le mot de passe : `SEED_DEMO_PASSWORD` dans `.env`, puis relancer
`docker compose up -d --force-recreate backend` et `scripts.preparer_pilote`.
Ces comptes servent uniquement à la démonstration : le seed refuse de tourner en production.

Deux petits documents fictifs sont fournis pour montrer la réindexation :
`backend/seed/demo/frais_inscription_demo_v1.txt` (frais de dossier 150 TND) et `..._v2.txt` (200 TND).

## 5. Scénario de présentation (10 minutes)

| # | Écran | Action | Ce qu'on montre |
|---|-------|--------|-----------------|
| 1 | Assistant (`/`) | Demander « Quelles formations propose l'IIT ? » | Réponse appuyée sur des sources officielles, sans invention |
| 2 | `/orientation` | Terminale, Mathématiques, informatique, Licence, moyenne 14 | Formations recommandées avec leurs raisons |
| 3 | `/formations` puis `/tarifs` | Ouvrir une fiche | Seules les 4 formations publiées apparaissent |
| 4 | Assistant, connecté en candidat | « Je veux me préinscrire en Licence en Informatique » | Récapitulatif demandé ; rien n'est enregistré avant « Confirmer » |
| 5 | `/rendez-vous` | Choisir un créneau | Réservation possible après une préinscription soumise ; le créneau disparaît ensuite de la liste |
| 6 | `/dashboard/documents`, connecté en responsable | Importer et publier `frais_inscription_demo_v1.txt`, attendre l'indexation, demander « Quels sont les frais de dossier ? » | Réponse : 150 TND |
| 7 | Même écran | Importer `frais_inscription_demo_v2.txt` comme nouvelle version du même document, publier, attendre, redemander | Réponse : 200 TND, plus 150 |
| 8 | `/backoffice`, connecté en responsable | Parcourir formations, tarifs, suivi des candidats | Gestion côté établissement |

Les étapes 6 et 7 demandent `SYNC_AUTO_ACTIVE=true` dans `.env` (valeur par défaut dans
`.env.example`) et Ollama démarré. Compter une à deux minutes d'indexation.

Les parcours d'équivalence de notes et d'entretien existent côté API (testés automatiquement, voir
`docs/tests/SA-101-validation-parcours.md`) mais n'ont pas encore d'écran : les montrer dans
http://localhost:8000/docs si besoin.

## 6. Arrêter, relancer, remettre à zéro

```powershell
docker compose stop            # arrêter, en gardant les données
docker compose up -d           # relancer
docker compose down -v         # TOUT effacer, base comprise (puis refaire la section 3)
```

Si les créneaux de démo sont passés, relancer `docker compose exec backend python -m scripts.preparer_pilote`
en ajoute de nouveaux.

## 7. Dépannage

| Symptôme | Cause probable | Solution |
|----------|----------------|----------|
| `failed to connect to the docker API` | Docker Desktop n'est pas démarré | Lancer Docker Desktop, attendre, réessayer |
| Le script dit « la base n'est pas à jour » | migrations non appliquées | `docker compose exec backend alembic upgrade head` |
| Page « Hors ligne » / erreur réseau | le port du front n'est pas dans `CORS_ORIGINS` | Ajouter ce port dans `.env`, puis `docker compose up -d --force-recreate backend` |
| Une modification de `.env` n'a aucun effet | `docker compose restart` ne relit pas `.env` | `docker compose up -d --force-recreate backend` |
| `Port 3000 is in use` | un autre programme (WSL) tient le port | Utiliser le port affiché par `npm run dev` (3002), déjà autorisé |
| Plusieurs `npm run dev` en même temps | anciens serveurs restés ouverts | `Get-Process node \| Stop-Process -Force`, puis relancer un seul |
| Le chat répond « Hors ligne » ou ne répond pas | Ollama arrêté ou modèle absent | `ollama list` doit montrer `qwen2.5:3b` et `bge-m3` |
| Réponses très lentes | petit modèle sur CPU ou GPU modeste | Attendre 20 à 60 secondes ; augmenter `LLM_TIMEOUT_SECONDES` |
| `curl` se comporte bizarrement | `curl` est un alias PowerShell | Écrire `curl.exe` |
| Le front plante au premier chargement | cache `.next` périmé | `Remove-Item -Recurse -Force frontend\.next`, puis `npm run dev` |

## 8. Vérifier que tout fonctionne

```powershell
docker compose exec backend python -m pytest -q
cd frontend
npx vitest run
```

Un test peut échouer selon la configuration locale : `test_llm_service` attend la valeur par défaut
`LLM_MAX_TOKENS=1500` ; si ton `.env` en met une autre, il échoue sans que l'application soit en cause.
