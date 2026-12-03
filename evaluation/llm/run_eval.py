import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import APIError, APITimeoutError, OpenAI, RateLimitError

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_QUESTIONS = BASE_DIR / "data" / "questions_fr.json"
DEFAULT_CONFIG = BASE_DIR / "config" / "models.yaml"
RESULTS_DIR = BASE_DIR / "results"

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
THINK_TAG_RE = re.compile(r"</?think>", flags=re.IGNORECASE)


def retirer_blocs_think(texte: str) -> tuple[str, bool]:
    if not texte:
        return "", False
    a_think = bool(THINK_BLOCK_RE.search(texte) or THINK_TAG_RE.search(texte))
    nettoye = THINK_BLOCK_RE.sub("", texte)
    nettoye = THINK_TAG_RE.sub("", nettoye).strip()
    return nettoye, a_think


def normaliser_modele(m: dict) -> dict:
    modele_id = m.get("name") or m.get("id")
    if not modele_id:
        raise ValueError("Chaque entrée de modèle doit définir 'name' ou 'id'.")
    api_model = m.get("model") or modele_id
    nom_affiche = m.get("nom_affiche") or f"{modele_id} ({api_model})"
    fournisseur = m.get("fournisseur") or ("Ollama (Local)" if "localhost" in str(m.get("base_url", "")) else "API")
    return {
        "id": modele_id,
        "api_model": api_model,
        "nom_affiche": nom_affiche,
        "fournisseur": fournisseur,
        "type": m.get("type", "unknown"),
        "base_url": m.get("base_url", "http://localhost:11434/v1"),
        "api_key_env": m.get("api_key_env"),
        "warmup": bool(m.get("warmup", False)),
        "timeout_s": m.get("timeout_s"),
        "max_tokens": m.get("max_tokens"),
        "user_suffix": m.get("user_suffix") or "",
        "extra_body": m.get("extra_body"),
        "price_in_per_mtok": float(m.get("price_in_per_mtok", m.get("prix_entree_1m", 0.0) or 0.0)),
        "price_out_per_mtok": float(m.get("price_out_per_mtok", m.get("prix_sortie_1m", 0.0) or 0.0)),
    }


def construire_prompt_utilisateur(item: dict, user_suffix: str = "") -> str:
    contexte = item.get("contexte")
    question = item["question"].strip()
    if contexte:
        base = (
            f"Contexte officiel :\n{contexte.strip()}\n\n"
            f"Question de l'étudiant :\n{question}"
        )
    else:
        base = (
            "Contexte officiel :\nAucun document officiel disponible pour cette demande.\n\n"
            f"Question de l'étudiant :\n{question}"
        )
    return f"{base}{user_suffix}" if user_suffix else base


def verifier_automatiquement(reponse: str, item: dict, succes_appel: bool = True) -> dict:
    texte = reponse or ""
    mots_cles = item.get("mots_cles") or []
    mots_interdits = item.get("mots_interdits") or []

    if not succes_appel or not texte.strip():
        return {
            "mots_cles_ok": False,
            "ratio_mots_cles": 0.0,
            "mots_interdits_trouves": [],
            "fausse_info_detectee": False,
            "echec_compte_comme_erreur": True,
        }

    cles_trouvees = [
        pat for pat in mots_cles if re.search(pat, texte, flags=re.IGNORECASE)
    ]
    interdits_trouves = [
        pat for pat in mots_interdits if re.search(pat, texte, flags=re.IGNORECASE)
    ]

    score_cles = (len(cles_trouvees) / len(mots_cles)) if mots_cles else 1.0
    mots_cles_ok = len(cles_trouvees) == len(mots_cles)
    a_fausse_info = len(interdits_trouves) > 0
    echec_eval = (not mots_cles_ok) or a_fausse_info

    return {
        "mots_cles_ok": mots_cles_ok,
        "ratio_mots_cles": round(score_cles, 3),
        "mots_interdits_trouves": interdits_trouves,
        "fausse_info_detectee": a_fausse_info,
        "echec_compte_comme_erreur": echec_eval,
    }


def appeler_modele_avec_reprise(
    client: OpenAI,
    api_model: str,
    prompt_systeme: str,
    prompt_user: str,
    temperature: float,
    max_tokens: int,
    timeout_s: float,
    max_retries: int,
    extra_body: dict | None = None,
) -> dict:
    reprises = 0
    dernier_err = None

    kwargs = {
        "model": api_model,
        "messages": [
            {"role": "system", "content": prompt_systeme},
            {"role": "user", "content": prompt_user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "timeout": timeout_s,
    }
    if extra_body:
        kwargs["extra_body"] = extra_body

    for tentative in range(max_retries + 1):
        debut = time.perf_counter()
        try:
            resp = client.chat.completions.create(**kwargs)
            latence_ms = (time.perf_counter() - debut) * 1000.0
            choice = resp.choices[0]
            contenu_brut = choice.message.content or ""
            contenu, contenait_think = retirer_blocs_think(contenu_brut)
            finish_reason = choice.finish_reason

            usage = resp.usage
            tokens_in = usage.prompt_tokens if usage else 0
            tokens_out = usage.completion_tokens if usage else 0

            erreur_type = None
            cause_reponse_vide = None

            if not contenu:
                if contenait_think and finish_reason == "length":
                    cause_reponse_vide = "uniquement_bloc_think_tronque_max_tokens"
                elif finish_reason == "length":
                    cause_reponse_vide = "contenu_vide_max_tokens_atteint"
                elif contenait_think:
                    cause_reponse_vide = "uniquement_bloc_think_sans_reponse_visible"
                else:
                    cause_reponse_vide = f"contenu_vide_finish_reason_{finish_reason or 'inconnu'}"
                erreur_type = "reponse_vide"
            elif finish_reason == "length":
                erreur_type = "reponse_tronquee"

            return {
                "succes": erreur_type is None,
                "erreur_type": erreur_type,
                "cause_reponse_vide": cause_reponse_vide,
                "erreur_detail": cause_reponse_vide,
                "reponse": contenu,
                "reponse_brute": contenu_brut if contenait_think else None,
                "contenait_think": contenait_think,
                "finish_reason": finish_reason,
                "latence_ms": round(latence_ms, 2),
                "tokens_entree": tokens_in,
                "tokens_sortie": tokens_out,
                "reprises": reprises,
            }

        except RateLimitError as e:
            dernier_err = f"rate_limit: {e}"
            if tentative < max_retries:
                reprises += 1
                time.sleep(2 ** tentative)
                continue
            return {
                "succes": False,
                "erreur_type": "rate_limit_429",
                "cause_reponse_vide": "rate_limit_429",
                "erreur_detail": dernier_err,
                "reponse": "",
                "reponse_brute": None,
                "contenait_think": False,
                "finish_reason": None,
                "latence_ms": round((time.perf_counter() - debut) * 1000.0, 2),
                "tokens_entree": 0,
                "tokens_sortie": 0,
                "reprises": reprises,
            }
        except APITimeoutError as e:
            dernier_err = f"timeout: {e}"
            if tentative < max_retries:
                reprises += 1
                continue
            return {
                "succes": False,
                "erreur_type": "timeout",
                "cause_reponse_vide": "timeout",
                "erreur_detail": dernier_err,
                "reponse": "",
                "reponse_brute": None,
                "contenait_think": False,
                "finish_reason": None,
                "latence_ms": round((time.perf_counter() - debut) * 1000.0, 2),
                "tokens_entree": 0,
                "tokens_sortie": 0,
                "reprises": reprises,
            }
        except APIError as e:
            status = getattr(e, "status_code", "unknown")
            dernier_err = f"api_error_{status}: {e}"
            if tentative < max_retries and isinstance(status, int) and status >= 500:
                reprises += 1
                time.sleep(1.5 * (tentative + 1))
                continue
            return {
                "succes": False,
                "erreur_type": "erreur_http",
                "cause_reponse_vide": f"erreur_http_{status}",
                "erreur_detail": dernier_err,
                "reponse": "",
                "reponse_brute": None,
                "contenait_think": False,
                "finish_reason": None,
                "latence_ms": round((time.perf_counter() - debut) * 1000.0, 2),
                "tokens_entree": 0,
                "tokens_sortie": 0,
                "reprises": reprises,
            }
        except Exception as e:
            return {
                "succes": False,
                "erreur_type": "erreur_inattendue",
                "cause_reponse_vide": "erreur_inattendue",
                "erreur_detail": str(e),
                "reponse": "",
                "reponse_brute": None,
                "contenait_think": False,
                "finish_reason": None,
                "latence_ms": round((time.perf_counter() - debut) * 1000.0, 2),
                "tokens_entree": 0,
                "tokens_sortie": 0,
                "reprises": reprises,
            }


def main():
    parser = argparse.ArgumentParser(description="Évaluation multi-LLM SmartCampus AI (SA-33)")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--limit", type=int, default=None, help="Limiter aux N premières questions")
    parser.add_argument("--repeats", type=int, default=None, help="Nombre de passes (défaut: config)")
    parser.add_argument("--pause", type=float, default=0.0, help="Pause en secondes entre chaque requête")
    parser.add_argument("--dry-run", action="store_true", help="Vérifie la config sans appeler les API")
    parser.add_argument("--models", type=str, default=None, help="Noms/IDs des modèles à tester, séparés par virgules")
    parser.add_argument("--max-tokens", type=int, default=None, help="Remplace max_tokens global de config")
    parser.add_argument("--prompt-file", type=Path, default=None, help="Fichier texte remplaçant le prompt système")
    parser.add_argument("--reprendre", type=Path, default=None, help="Ancien raw_*.jsonl : conserve les réussites")
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    params = config.get("parametres", {})
    if args.max_tokens:
        params["max_tokens"] = args.max_tokens

    prompt_systeme = config["prompt_systeme"].strip()
    if args.prompt_file:
        prompt_systeme = args.prompt_file.read_text(encoding="utf-8").strip()

    brut_modeles = config.get("models") or config.get("modeles") or []
    modeles = [normaliser_modele(m) for m in brut_modeles]

    if args.models:
        ids_demandes = [x.strip() for x in args.models.split(",") if x.strip()]
        modeles = [m for m in modeles if m["id"] in ids_demandes or m["api_model"] in ids_demandes]
        connus = {m["id"] for m in modeles} | {m["api_model"] for m in modeles}
        inconnus = set(ids_demandes) - connus
        if inconnus:
            raise SystemExit(f"Modèle(s) inconnu(s) dans models.yaml : {inconnus}")

    questions_brutes = args.questions.read_text(encoding="utf-8")
    empreinte_questions = hashlib.sha256(questions_brutes.encode("utf-8")).hexdigest()[:16]
    questions = json.loads(questions_brutes)
    if args.limit:
        questions = questions[: args.limit]

    default_passes = params.get("repeats", params.get("passes", 1))
    passes = args.repeats if args.repeats is not None else default_passes
    total_requetes = len(modeles) * len(questions) * passes

    if args.dry_run:
        print("=== MODE DRY-RUN (0 requête envoyée) ===")
        print(f"Fichier questions  : {args.questions}")
        print(f"Questions chargées : {len(questions)} (empreinte SHA256: {empreinte_questions})")
        print(f"Passes par modèle  : {passes}")
        print(f"Modèles configurés : {[m['id'] for m in modeles]}")
        for m in modeles:
            print(
                f"  - {m['id']} (model={m['api_model']}, warmup={m['warmup']}, "
                f"timeout_s={m['timeout_s'] or params.get('timeout_s', params.get('timeout_secondes', 120))}, "
                f"max_tokens={m['max_tokens'] or params.get('max_tokens', 600)}, "
                f"suffix={m['user_suffix']!r}, extra_body={m['extra_body']})"
            )
        print(f"Total requêtes     : {total_requetes}")
        print("\n--- Prompt système ---")
        print(prompt_systeme)
        if questions:
            suffix_q1 = modeles[0]["user_suffix"] if modeles else ""
            print(f"\n--- Exemple prompt utilisateur (Q1, suffix={suffix_q1!r}) ---")
            print(construire_prompt_utilisateur(questions[0], suffix_q1))
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    raw_path = RESULTS_DIR / f"raw_{horodatage}.jsonl"
    meta_path = RESULTS_DIR / f"meta_{horodatage}.json"

    meta = {
        "date_utc": horodatage,
        "fichier_questions": str(args.questions),
        "empreinte_questions": empreinte_questions,
        "nb_questions": len(questions),
        "passes": passes,
        "parametres": params,
        "modeles": modeles,
        "prompt_file": str(args.prompt_file) if args.prompt_file else None,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    clients = {}
    for m in modeles:
        env_var = m.get("api_key_env")
        if env_var:
            cle = os.getenv(env_var)
            if not cle:
                raise RuntimeError(f"Variable d'environnement manquante : {env_var} pour le modèle {m['id']}")
        else:
            cle = "ollama-local"
        clients[m["id"]] = OpenAI(api_key=cle, base_url=m["base_url"])

    # Échauffement (warmup) des modèles locaux avant les mesures (non enregistré dans raw_*.jsonl)
    for m in modeles:
        if m["warmup"]:
            timeout_m = m["timeout_s"] or params.get("timeout_s", params.get("timeout_secondes", 180))
            max_tok_m = m["max_tokens"] or params.get("max_tokens", 600)
            prompt_wu = f"Réponds simplement par OK.{m['user_suffix']}"
            t0 = time.perf_counter()
            appeler_modele_avec_reprise(
                client=clients[m["id"]],
                api_model=m["api_model"],
                prompt_systeme="Tu es un assistant concis.",
                prompt_user=prompt_wu,
                temperature=0.0,
                max_tokens=min(max_tok_m, 64),
                timeout_s=timeout_m,
                max_retries=0,
                extra_body=m["extra_body"],
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            print(f"[WARMUP] {m['id']} ({m['api_model']}) chauffé en {dt_ms:.1f} ms (exclu des mesures)")

    deja_faits = {}
    if args.reprendre:
        for ligne in args.reprendre.read_text(encoding="utf-8").splitlines():
            if ligne.strip():
                r = json.loads(ligne)
                if r.get("succes"):
                    deja_faits[(r["passe"], r["modele_id"], r["question_id"])] = r
        print(f"Reprise : {len(deja_faits)} réponses réussies conservées")

    compteur = 0
    temp_globale = params.get("temperature", 0.2)
    max_tok_global = params.get("max_tokens", 600)
    timeout_global = params.get("timeout_s", params.get("timeout_secondes", 180))
    retries_globaux = params.get("max_retries", 2)

    with raw_path.open("w", encoding="utf-8") as f_out:
        for passe in range(1, passes + 1):
            for m in modeles:
                client = clients[m["id"]]
                timeout_m = m["timeout_s"] if m["timeout_s"] is not None else timeout_global
                max_tok_m = m["max_tokens"] if m["max_tokens"] is not None else max_tok_global

                for idx, item in enumerate(questions, start=1):
                    compteur += 1
                    q_id = item.get("id", f"Q{idx:02d}")
                    cle_reprise = (passe, m["id"], q_id)
                    if cle_reprise in deja_faits:
                        f_out.write(json.dumps(deja_faits[cle_reprise], ensure_ascii=False) + "\n")
                        f_out.flush()
                        continue

                    prompt_user = construire_prompt_utilisateur(item, m["user_suffix"])

                    res = appeler_modele_avec_reprise(
                        client=client,
                        api_model=m["api_model"],
                        prompt_systeme=prompt_systeme,
                        prompt_user=prompt_user,
                        temperature=temp_globale,
                        max_tokens=max_tok_m,
                        timeout_s=timeout_m,
                        max_retries=retries_globaux,
                        extra_body=m["extra_body"],
                    )

                    cout_usd = (
                        res["tokens_entree"] * m["price_in_per_mtok"]
                        + res["tokens_sortie"] * m["price_out_per_mtok"]
                    ) / 1_000_000.0

                    verif_auto = verifier_automatiquement(res["reponse"], item, succes_appel=res["succes"])

                    enregistrement = {
                        "passe": passe,
                        "modele_id": m["id"],
                        "api_model": m["api_model"],
                        "modele_nom": m["nom_affiche"],
                        "fournisseur": m["fournisseur"],
                        "question_id": q_id,
                        "categorie": item.get("categorie", "inconnue"),
                        "groupe": item.get("groupe"),
                        "question": item["question"],
                        "contexte": item.get("contexte"),
                        "reponse_attendue": item.get("reponse_attendue", ""),
                        "comportement_attendu": item.get("comportement_attendu", ""),
                        "cout_usd": round(cout_usd, 8),
                        "verif_auto": verif_auto,
                        **res,
                    }
                    f_out.write(json.dumps(enregistrement, ensure_ascii=False) + "\n")
                    f_out.flush()

                    statut = "OK" if res["succes"] else f"ERR({res['erreur_type']})"
                    print(
                        f"[{compteur}/{total_requetes}] Passe {passe} | {m['id']} | {q_id} -> "
                        f"{statut} ({res['latence_ms']} ms)"
                    )

                    if args.pause > 0:
                        time.sleep(args.pause)

    print(f"\nTerminé ! Résultats bruts : {raw_path}")
    print(f"Métadonnées : {meta_path}")


if __name__ == "__main__":
    main()