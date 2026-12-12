"""Client du modèle d'embedding (SA-45).

Le modèle retenu est `bge-m3` (BAAI, licence MIT) servi par Ollama : multilingue (français,
arabe, anglais), vecteurs de 1024 dimensions, pas de préfixe à ajouter aux textes.
L'appel passe par l'API compatible OpenAI (`POST {base}/embeddings`) : on peut changer
de fournisseur par la configuration, sans toucher au code.

Les vecteurs rendus sont normalisés (longueur 1) : la similarité cosinus devient un
simple produit scalaire pour la recherche (SA-46).
"""
import logging
import math
import time

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Erreur d'appel au modèle d'embedding (message sûr, sans clé ni détail interne)."""

    def __init__(self, message: str = "Le service d'embedding a rencontré une erreur."):
        self.message = message
        super().__init__(message)


def _normaliser(vecteur: list[float]) -> list[float]:
    norme = math.sqrt(sum(x * x for x in vecteur))
    if norme == 0:
        raise EmbeddingError("Le modèle d'embedding a renvoyé un vecteur nul.")
    return [x / norme for x in vecteur]


def _appeler(client: httpx.Client, lot: list[str]) -> list[list[float]]:
    url = settings.embedding_base_url.rstrip("/") + "/embeddings"
    entetes = {}
    if settings.embedding_api_key:
        entetes["Authorization"] = f"Bearer {settings.embedding_api_key.get_secret_value()}"
    corps = {"model": settings.embedding_model, "input": lot}

    for tentative in range(settings.embedding_max_retries + 1):
        derniere = tentative == settings.embedding_max_retries
        try:
            reponse = client.post(url, json=corps, headers=entetes, timeout=settings.embedding_timeout_secondes)
        except httpx.TimeoutException:
            if derniere:
                raise EmbeddingError("Le service d'embedding a mis trop de temps à répondre.")
        except httpx.HTTPError as exc:
            logger.warning("Embedding : erreur réseau (%s)", type(exc).__name__)
            if derniere:
                raise EmbeddingError("Le service d'embedding est injoignable (Ollama est-il démarré ?).")
        else:
            if reponse.status_code == 404:
                raise EmbeddingError(f"Modèle d'embedding introuvable : lancez « ollama pull {settings.embedding_model} ».")
            if reponse.status_code in (401, 403):
                raise EmbeddingError("Accès refusé par le service d'embedding.")
            if reponse.status_code >= 500 or reponse.status_code == 429:
                logger.warning("Embedding : statut %s", reponse.status_code)
                if derniere:
                    raise EmbeddingError("Le service d'embedding est momentanément indisponible.")
            elif reponse.status_code >= 400:
                logger.warning("Embedding : statut %s", reponse.status_code)
                raise EmbeddingError("Le service d'embedding a refusé la requête.")
            else:
                return _lire(reponse, len(lot))
        time.sleep(min(2 ** tentative, 5))
    raise EmbeddingError()  # jamais atteint


def _lire(reponse: httpx.Response, attendus: int) -> list[list[float]]:
    try:
        donnees = sorted(reponse.json()["data"], key=lambda d: d["index"])
        vecteurs = [[float(x) for x in d["embedding"]] for d in donnees]
    except (ValueError, KeyError, TypeError):
        raise EmbeddingError("Le service d'embedding a renvoyé une réponse inexploitable.")
    if len(vecteurs) != attendus:
        raise EmbeddingError("Le service d'embedding n'a pas renvoyé un vecteur par texte.")
    for v in vecteurs:
        if len(v) != settings.embedding_dimension:
            raise EmbeddingError(
                f"Dimension inattendue : {len(v)} au lieu de {settings.embedding_dimension} "
                "(EMBEDDING_DIMENSION ne correspond pas au modèle).")
    return [_normaliser(v) for v in vecteurs]


def generer_embeddings(textes: list[str], http_client: httpx.Client | None = None) -> list[list[float]]:
    """Un vecteur normalisé par texte, dans le même ordre. Envoie les textes par lots."""
    if not textes:
        return []
    client = http_client or httpx.Client()
    try:
        vecteurs: list[list[float]] = []
        taille = max(1, settings.embedding_taille_lot)
        for i in range(0, len(textes), taille):
            vecteurs.extend(_appeler(client, textes[i:i + taille]))
        return vecteurs
    finally:
        if http_client is None:
            client.close()