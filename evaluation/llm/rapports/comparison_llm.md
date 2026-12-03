# Rapport d'évaluation comparative des LLMs locaux (SA-33) — SmartCampus AI

## 1. Contexte et environnement matériel
- **Périmètre** : SmartCampus AI (IIT, ISB, ISA), exécution 100 % locale via Ollama (API compatible OpenAI sur `http://localhost:11434/v1`), coût local nul (`$0.0000` / 1 000 requêtes).
- **Machine** : PC portable Lenovo (`DESKTOP-EP3NSOL`), Windows 10, **Intel Core i5-11320H @ 3.20 GHz**, **16 Go de RAM** (15,8 Go utilisables), **sans GPU dédié** (inférence sur CPU).
- **Prétraitements & protocole** : phase de `warmup` exclue des mesures de latence, blocs `<think>` retirés le cas échéant, enregistrement de la cause des réponses vides, notation humaine en aveugle (`justesse`, `pertinence`, `qualite_francais` sur `/2` dans `a_noter.csv`).

## 2. Modèles évalués (`ollama show`)
- **`qwen2.5-7b`** (`qwen2.5:7b`, quantification `Q4_K_M`) : évalué en qualité (34 questions) et en latence multi-passes (10 questions × 3 passes).
- **`qwen3-8b`** (`qwen3:8b`, quantification `Q4_K_M`, `user_suffix: " /no_think"`) : évalué en qualité (34 questions) et en latence multi-passes (10 questions × 3 passes).
- **`gemma3-4b`** (`gemma3:4b`, quantification `Q4_K_M`) : évalué en qualité (34 questions, 0 erreur technique) ; arrêté en latence multi-passes (`raw_20261128_021512.jsonl`) après 9 appels consécutifs en `timeout` (`> 180 s`) et instabilité/crash machine sur CPU.

## 3. Résultats — Évaluation qualité (`raw_20261128_002349.jsonl` + `a_noter.csv`)

| Modèle | Note humaine (/2) | Mots-clés (%) | Échecs eval auto (%) | Fausses infos (auto) | Cohérence reform. (%) | Latence méd. (ms) | Latence p95 (ms) | Erreurs (%) | Score global (/100) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemma 3 4B (`gemma3-4b`) | 1.94 | 88.2% | 11.8% | 0 | 100.0% | 5017.9 | 11786.1 | 0.0% | **96.8** |
| Qwen 2.5 7B (`qwen2.5-7b`) | 1.95 | 85.3% | 14.7% | 0 | 100.0% | 10420.0 | 37960.6 | 0.0% | **95.2** |
| Qwen 3 8B no-think (`qwen3-8b`) | 1.98 | 91.2% | 8.8% | 0 | 100.0% | 48268.9 | 78975.4 | 0.0% | **82.8** |

## 4. Résultats — Latence multi-passes (`raw_latence_qwen.jsonl`, 10 questions × 3 passes)

| Modèle | Mots-clés (%) | Échecs eval auto (%) | Fausses infos (auto) | Cohérence reform. (%) | Latence méd. (ms) | Latence p95 (ms) | Erreurs (%) | Score global (/100) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen 2.5 7B (`qwen2.5-7b`) | 90.0% | 10.0% | 0 | 100.0% | 9975.1 | 14398.2 | 0.0% | **91.3** |
| Qwen 3 8B no-think (`qwen3-8b`) | 96.7% | 3.3% | 0 | 100.0% | 45362.4 | 68052.9 | 0.0% | **81.7** |

## 5. Analyse des erreurs, limites et cas `gemma3-4b`
- **Aucune erreur technique** sur le run qualité complet (`102` requêtes) ni sur les passes de latence complétées pour `qwen2.5-7b` (`30` requêtes) et `qwen3-8b` (`30` requêtes).
- **Cas `gemma3-4b`** : bien que rapide en passe unique qualité (`5,02 s` de médiane), l'enchaînement multi-passes sur CPU a provoqué des `timeout` (`> 180 s`) et un plantage de la machine lors de l'interruption, justifiant de ne pas poursuivre ce run local.
- **Nuance sur les échecs d'évaluation et fiabilité** : l'absence de fausse information signalée par le contrôle automatique (`0`) ne signifie pas une fiabilité absolue (« zéro hallucination ») ; certains échecs d'évaluation automatique reflètent des contraintes de formulation/mots-clés ou de formatage numérique (par exemple les espaces dans les montants en TND), et certaines réponses présentent des oublis partiels ou formulations imprécises relevées dans `a_noter.csv`.
- **Limites & suite (`SA-34`)** : les latences mesurées reflètent une exécution CPU sans GPU et ne sont pas transposables à un serveur GPU. L'évaluation approfondie du dialecte tunisien (Derja / Arabizi) fera l'objet de la tâche **SA-34**.

## 6. Décision finale
- **Modèle retenu : `qwen2.5-7b` (`Qwen 2.5 7B (Ollama Local)`)**. Il offre le meilleur compromis global sur notre matériel CPU local (score **95,2 / 100** en qualité, **91,3 / 100** en latence multi-passes), avec une latence médiane d'environ **10 s** (contre ~45–48 s pour `qwen3-8b`) et une qualité humaine très élevée (**1,95 / 2**). `qwen3-8b` reste une alternative ponctuelle lorsque la latence élevée (~4,5× supérieure) n'est pas bloquante.
