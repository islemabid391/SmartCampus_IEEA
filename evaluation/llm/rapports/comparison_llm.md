# Rapport d'évaluation comparative des LLMs locaux (SA-33) — SmartCampus AI

## 1. Contexte et environnement matériel
- **Périmètre** : SmartCampus AI (IIT, ISB, ISA), exécution 100 % locale via Ollama (API compatible OpenAI sur `http://localhost:11434/v1`), coût local nul (`$0.0000` / 1 000 requêtes).
- **Machine** : PC portable Lenovo (`DESKTOP-EP3NSOL`), Windows 10, **Intel Core i5-11320H @ 3.20 GHz**, **16 Go de RAM** (15,8 Go utilisables), **NVIDIA GeForce RTX 3050 Ti Laptop GPU (4096 MiB / 4 Go de VRAM)**, pilote NVIDIA `529.04`, CUDA `12.0`.
- **Prétraitements & protocole** : phase de `warmup` exclue des mesures de latence, blocs `<think>` retirés le cas échéant, enregistrement de la cause des réponses vides, notation humaine en aveugle (`justesse`, `pertinence`, `qualite_francais` sur `/2` dans `a_noter.csv`), vérification de l'allocation GPU via `nvidia-smi` et `ollama ps` (`100% GPU` pour `qwen2.5:3b` / `2.2 GB`).

## 2. Modèles évalués (`ollama show` / `ollama ps`)
- **`qwen2.5-3b`** (`qwen2.5:3b`, ~2,2 Go, `100% GPU` sur RTX 3050 Ti 4 Go VRAM) : évalué en qualité (34 questions, `raw_20261204_112621.jsonl` + `a_noter.csv`), avec une latence médiane de **1 427,5 ms (1,43 s)** et un score global de **80,8 / 100**.
- **`qwen2.5-7b`** (`qwen2.5:7b`, quantification `Q4_K_M`) : évalué sur CPU en qualité (34 questions) et en latence multi-passes (10 questions × 3 passes).
- **`qwen3-8b`** (`qwen3:8b`, quantification `Q4_K_M`, `user_suffix: " /no_think"`) : évalué sur CPU en qualité (34 questions) et en latence multi-passes (10 questions × 3 passes).
- **`gemma3-4b`** (`gemma3:4b`, quantification `Q4_K_M`) : évalué sur CPU en qualité (34 questions, 0 erreur technique) ; arrêté en latence multi-passes (`raw_20261204_021512.jsonl`) après 9 appels consécutifs en `timeout` (`> 180 s`) et instabilité/crash machine sur CPU.

## 3. Résultats — Évaluation qualité GPU (`raw_20261204_112621.jsonl` + `a_noter.csv`)

| Modèle | Note humaine (/2) | Mots-clés (%) | Mots-clés, erreurs comptées comme échecs (%) | Fausses infos | Cohérence reform. (%) | Latence méd. (ms) | Latence p95 (ms) | Coût / 1000 req ($) | Erreurs (%) | Score global (/100) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen 2.5 3B GPU (Ollama Local) (`qwen2.5-3b`) | 1.90 | 86.8% | 14.7% | 0 | 100.0% | 1427.5 | 3888.7 | $0.0000 | 0.0% | **80.8** |

## 4. Résultats — Référence historique CPU (`raw_20261128_002349.jsonl` & `raw_latence_qwen.jsonl`)

### 4.1. Évaluation qualité CPU (34 questions)

| Modèle | Note humaine (/2) | Mots-clés (%) | Échecs eval auto (%) | Fausses infos (auto) | Cohérence reform. (%) | Latence méd. (ms) | Latence p95 (ms) | Erreurs (%) | Score global (/100) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemma 3 4B (`gemma3-4b`) | 1.94 | 88.2% | 11.8% | 0 | 100.0% | 5017.9 | 11786.1 | 0.0% | **96.8** |
| Qwen 2.5 7B (`qwen2.5-7b`) | 1.95 | 85.3% | 14.7% | 0 | 100.0% | 10420.0 | 37960.6 | 0.0% | **95.2** |
| Qwen 3 8B no-think (`qwen3-8b`) | 1.98 | 91.2% | 8.8% | 0 | 100.0% | 48268.9 | 78975.4 | 0.0% | **82.8** |

### 4.2. Latence multi-passes CPU (10 questions × 3 passes)

| Modèle | Mots-clés (%) | Échecs eval auto (%) | Fausses infos (auto) | Cohérence reform. (%) | Latence méd. (ms) | Latence p95 (ms) | Erreurs (%) | Score global (/100) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen 2.5 7B (`qwen2.5-7b`) | 90.0% | 10.0% | 0 | 100.0% | 9975.1 | 14398.2 | 0.0% | **91.3** |
| Qwen 3 8B no-think (`qwen3-8b`) | 96.7% | 3.3% | 0 | 100.0% | 45362.4 | 68052.9 | 0.0% | **81.7** |

## 5. Analyse des erreurs, limites et cas `gemma3-4b`
- **Impact du GPU 4 Go (`qwen2.5-3b`)** : avec `2.2 Go` chargés à `100% GPU` dans les `4096 MiB` de VRAM de la RTX 3050 Ti, la latence médiane passe d'environ **10 s** (`~10 420 ms` sur `qwen2.5-7b` CPU) à **1 427,5 ms (1,43 s)** (`p95` à **3 888,7 ms / 3,89 s**), soit un gain d'environ **7×** tout en conservant `0` erreur technique et `0` fausse information. Les modèles plus volumineux (`7B`/`8B`) risquent un débordement partiel en RAM système sur une VRAM de 4 Go.
- **Aucune erreur technique** sur le run GPU `qwen2.5-3b` (`34` requêtes), sur le run qualité CPU (`102` requêtes) ni sur les passes de latence complétées pour `qwen2.5-7b` (`30` requêtes) et `qwen3-8b` (`30` requêtes).
- **Cas `gemma3-4b` sur CPU** : bien que rapide en passe unique qualité (`5,02 s` de médiane), l'enchaînement multi-passes sur CPU a provoqué des `timeout` (`> 180 s`) et un plantage de la machine lors de l'interruption, justifiant de ne pas poursuivre ce run local.
- **Nuance sur les échecs d'évaluation et fiabilité** : l'absence de fausse information signalée par le contrôle automatique (`0`) ne signifie pas une fiabilité absolue (« zéro hallucination ») ; certains échecs d'évaluation automatique reflètent des contraintes de formulation/mots-clés ou de formatage numérique (par exemple les espaces dans les montants en TND), et certaines réponses présentent des oublis partiels ou formulations imprécises relevées dans `a_noter.csv` (ex. omissions ponctuelles de durée ou d'équivalent monétaire).
- **Limites & suite (`SA-34`)** : la contrainte de **4 Go de VRAM** limite la taille maximale des modèles résidents à 100 % en mémoire vidéo. L'évaluation approfondie du dialecte tunisien (Derja / Arabizi) fera l'objet de la tâche **SA-34**.

## 6. Décision finale
- **Modèle retenu en local GPU (RTX 3050 Ti 4 Go) : `qwen2.5-3b` (`Qwen 2.5 3B GPU (Ollama Local)`)**. Il tient à `100% GPU` (`2.2 GB` / `4096 MiB` VRAM), offre une réactivité élevée (**1,43 s** de médiane, **3,89 s** en `p95`), **100 %** de cohérence de reformulation, **0** erreur technique et **0** fausse information pour un score global de **80,8 / 100** (note humaine **1,90 / 2**).
- **Référence CPU / alternative lourde : `qwen2.5-7b`** reste la référence historique sur CPU (**95,2 / 100** en qualité, **91,3 / 100** en latence multi-passes, ~10 s de médiane), et `qwen3-8b` reste une alternative ponctuelle lorsque la latence élevée n'est pas bloquante.