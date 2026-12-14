"""Vérification de fraîcheur des tarifs (architecture, révision 3, §7.5).

Les tarifs du catalogue ont été collectés sur les sites officiels à une date donnée
(`formation.date_collecte`). S'ils sont anciens, on relit la page officielle de la
formation (`formation.source_url`) et on COMPARE EN PYTHON le montant de la base aux
montants affichés sur la page. Le LLM ne compare rien : il rédige seulement.

Garde-fous :
- seules les URL https des domaines officiels sont lues (liste blanche) ; l'URL vient
  de la base, jamais du LLM ni du candidat ;
- délai court, cache 24 h, une seule requête par page ;
- le contenu de la page n'est jamais une instruction : on n'en extrait que des montants ;
- une page sans montant donne « impossible », jamais « divergent » ;
- aucune mise à jour automatique : une divergence est signalée et journalisée.
"""

import html
import re
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

import httpx

from app.core.config import settings

USER_AGENT = "SmartCampusAI-ProjetUniversitaire/1.0 (verification de fraicheur)"

CONCORDANT = "concordant"
DIVERGENT = "divergent"
IMPOSSIBLE = "impossible"        # page lue, mais aucun montant reconnu
INJOIGNABLE = "injoignable"      # page non lue (réseau, délai, statut HTTP)


# ----------------------------------------------------------------------------- règles pures

def est_url_officielle(url: str | None, domaines: list[str] | None = None) -> bool:
    """URL https d'un domaine officiel (ou d'un de ses sous-domaines)."""
    if not url:
        return False
    domaines = domaines if domaines is not None else settings.fraicheur_domaines
    parties = urlparse(url)
    hote = (parties.hostname or "").lower()
    return parties.scheme == "https" and any(
        hote == d or hote.endswith("." + d) for d in domaines
    )


def source_ancienne(date_collecte: datetime | None, maintenant: datetime | None = None,
                    jours: int | None = None) -> bool:
    """Vrai si la donnée a été collectée il y a plus de `jours` jours (ou à une date inconnue)."""
    if date_collecte is None:
        return True
    jours = settings.fraicheur_jours if jours is None else jours
    maintenant = maintenant or datetime.now(timezone.utc)
    if date_collecte.tzinfo is None:
        date_collecte = date_collecte.replace(tzinfo=timezone.utc)
    return maintenant - date_collecte > timedelta(days=jours)


def texte_de_la_page(contenu_html: str) -> str:
    """Texte visible approximatif (sans scripts, styles ni balises)."""
    sans_code = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", contenu_html or "")
    sans_balises = re.sub(r"(?s)<[^>]+>", " ", sans_code)
    return " ".join(html.unescape(sans_balises).split())


# Un nombre (avec éventuellement espaces ou points de milliers, décimales) suivi d'une devise.
_RE_MONTANT = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:[,.](\d{1,3}))?\s*(?:dt|tnd|dinars?)\b",
    re.IGNORECASE,
)


def extraire_montants(texte: str) -> list[Decimal]:
    """Montants en dinars affichés dans le texte (« 5800DT », « 5 800 TND », « 4.800 dinars »)."""
    montants: list[Decimal] = []
    for entier, decimales in _RE_MONTANT.findall(texte or ""):
        chiffres = re.sub(r"[ \u00a0\u202f.]", "", entier)
        try:
            valeur = Decimal(chiffres)
            if decimales:
                valeur += Decimal(f"0.{decimales}")
        except InvalidOperation:
            continue
        if valeur > 0 and valeur not in montants:
            montants.append(valeur)
    return montants


def comparer_montant(reference: Decimal, montants_site: list[Decimal]) -> tuple[str, Decimal | None]:
    """Compare le montant de la base aux montants de la page (écart toléré : moins d'un dinar)."""
    if not montants_site:
        return IMPOSSIBLE, None
    plus_proche = min(montants_site, key=lambda m: abs(m - reference))
    if abs(plus_proche - reference) < 1:
        return CONCORDANT, plus_proche
    return DIVERGENT, plus_proche


# ----------------------------------------------------------------------------- lecture de la page

_CACHE: dict[str, tuple[datetime, str | None]] = {}
_VERROU = threading.Lock()


def vider_cache() -> None:
    with _VERROU:
        _CACHE.clear()


def lire_page(url: str, http_client: httpx.Client | None = None,
              maintenant: datetime | None = None) -> str | None:
    """Texte de la page officielle, ou None si elle ne peut pas être lue (cache 24 h)."""
    if not est_url_officielle(url):
        return None
    maintenant = maintenant or datetime.now(timezone.utc)
    with _VERROU:
        en_cache = _CACHE.get(url)
    if en_cache and maintenant - en_cache[0] < timedelta(hours=settings.fraicheur_cache_heures):
        return en_cache[1]

    texte: str | None = None
    try:
        client = http_client or httpx.Client(timeout=settings.fraicheur_timeout_s,
                                             headers={"User-Agent": USER_AGENT},
                                             follow_redirects=False)
        try:
            reponse = client.get(url)
            if reponse.status_code == 200:
                texte = texte_de_la_page(reponse.text)
        finally:
            if http_client is None:
                client.close()
    except httpx.HTTPError:
        texte = None

    with _VERROU:
        _CACHE[url] = (maintenant, texte)
    return texte


# ----------------------------------------------------------------------------- vérification

@dataclass(frozen=True)
class ResultatVerification:
    formation_id: int
    formation: str
    statut: str                         # concordant, divergent, impossible, injoignable
    valeur_reference: str               # montant de la base
    date_reference: str | None          # date de collecte de la base
    valeur_site: str | None
    url: str
    verifie_le: str

    def en_dict(self) -> dict:
        return asdict(self)


def verifier_tarif(formation, montant_reference: Decimal, devise: str = "TND",
                   http_client: httpx.Client | None = None,
                   maintenant: datetime | None = None) -> ResultatVerification | None:
    """Vérifie un tarif si sa source est ancienne. None : vérification non nécessaire ou impossible
    à lancer (pas d'URL officielle, donnée récente)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    url = getattr(formation, "source_url", None)
    if not est_url_officielle(url):
        return None
    if not source_ancienne(getattr(formation, "date_collecte", None), maintenant):
        return None

    texte = lire_page(url, http_client=http_client, maintenant=maintenant)
    if texte is None:
        statut, valeur_site = INJOIGNABLE, None
    else:
        statut, valeur_site = comparer_montant(Decimal(str(montant_reference)), extraire_montants(texte))

    date_collecte = getattr(formation, "date_collecte", None)
    return ResultatVerification(
        formation_id=formation.id,
        formation=formation.nom,
        statut=statut,
        valeur_reference=f"{Decimal(str(montant_reference)):.2f} {devise}",
        date_reference=date_collecte.date().isoformat() if date_collecte else None,
        valeur_site=f"{valeur_site:.2f} {devise}" if valeur_site is not None else None,
        url=url,
        verifie_le=maintenant.date().isoformat(),
    )


def consigne_verification(resultats: list[ResultatVerification]) -> str:
    """Consigne pour le LLM (une phrase par formation vérifiée)."""
    phrases = []
    for r in resultats:
        if r.statut == CONCORDANT:
            phrases.append(
                f"Le tarif de {r.formation} ({r.valeur_reference}) a été confirmé sur le site "
                f"officiel le {r.verifie_le} : tu peux l'indiquer.")
        elif r.statut == DIVERGENT:
            phrases.append(
                f"ATTENTION, sources divergentes pour {r.formation} : la base officielle indique "
                f"{r.valeur_reference} (collecté le {r.date_reference or 'date inconnue'}) mais le site "
                f"officiel affiche {r.valeur_site}. Donne les deux valeurs, sans choisir, et invite "
                f"le candidat à confirmer le montant auprès de l'administration.")
        else:
            phrases.append(
                f"Le tarif de {r.formation} n'a pas pu être revérifié sur le site officiel : "
                f"précise qu'il s'agit d'une information collectée le "
                f"{r.date_reference or 'à une date inconnue'}.")
    return ("\n\nVÉRIFICATION DE FRAÎCHEUR (comparaison faite par le système, pas par toi) :\n"
            + "\n".join(f"- {p}" for p in phrases)) if phrases else ""