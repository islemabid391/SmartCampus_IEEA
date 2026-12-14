"""Veille des sites officiels (architecture, révision 3, §12.5).

Hors du chat (tâche planifiée ou lancement manuel par un responsable) :
1. relire chaque page officielle des fiches de formation (`formation.source_url`) ;
2. calculer une empreinte (SHA-256) du texte visible et la comparer à la précédente ;
3. page inchangée : noter seulement la date de vérification ;
4. page modifiée : comparer les montants affichés aux tarifs publiés de la base et
   SIGNALER les écarts au responsable (journal `veille_divergence`). Rien n'est jamais
   modifié automatiquement dans le catalogue : le responsable valide ;
5. page inaccessible plusieurs fois de suite : alerte (`veille_alerte`).

Réutilise les garde-fous de fraicheur_service : liste blanche, texte sans balises,
extraction des montants par regex.
"""

import hashlib
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalogue import Formation, Tarif
from app.models.veille import VeillePage
from app.services.audit_service import journaliser
from app.services.fraicheur_service import (
    USER_AGENT,
    comparer_montant,
    est_url_officielle,
    extraire_montants,
    texte_de_la_page,
    DIVERGENT,
)

logger = logging.getLogger("smartcampus.veille")

NOUVELLE = "nouvelle"
INCHANGEE = "inchangee"
MODIFIEE = "modifiee"
INACCESSIBLE = "inaccessible"


@dataclass
class BilanVeille:
    pages: int = 0
    inchangees: int = 0
    modifiees: int = 0
    nouvelles: int = 0
    inaccessibles: int = 0
    divergences: list[dict] = field(default_factory=list)
    alertes: list[str] = field(default_factory=list)


def urls_a_surveiller(db: Session) -> list[str]:
    """URL officielles des fiches de formation publiées (sans doublon)."""
    urls = db.scalars(
        select(Formation.source_url)
        .where(Formation.statut_publication == "publie", Formation.source_url.is_not(None))
        .distinct()
    ).all()
    return sorted(u for u in urls if est_url_officielle(u))


def empreinte(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _telecharger(url: str, client: httpx.Client) -> str | None:
    try:
        reponse = client.get(url)
    except httpx.HTTPError:
        return None
    return texte_de_la_page(reponse.text) if reponse.status_code == 200 else None


def divergences_tarifs(db: Session, url: str, montants_page: list[Decimal]) -> list[dict]:
    """Tarifs publiés des formations de cette page qui ne correspondent à aucun montant affiché."""
    lignes = db.execute(
        select(Formation, Tarif)
        .join(Tarif, Tarif.formation_id == Formation.id)
        .where(Formation.source_url == url, Tarif.statut_publication == "publie")
    ).all()
    ecarts = []
    for formation, tarif in lignes:
        statut, valeur_site = comparer_montant(Decimal(tarif.frais_scolarite), montants_page)
        if statut == DIVERGENT:
            ecarts.append({
                "formation_id": formation.id,
                "formation": formation.nom,
                "tarif_id": tarif.id,
                "valeur_base": f"{Decimal(tarif.frais_scolarite):.2f} {tarif.devise}",
                "valeur_site": f"{valeur_site:.2f} {tarif.devise}",
                "url": url,
            })
    return ecarts


def verifier_page(db: Session, url: str, client: httpx.Client,
                  maintenant: datetime, bilan: BilanVeille) -> str:
    """Vérifie une page et met à jour son suivi. Retourne le statut de la page."""
    page = db.scalar(select(VeillePage).where(VeillePage.url == url))
    texte = _telecharger(url, client)

    if texte is None:
        if page is None:
            page = VeillePage(url=url, montants=[], statut=INACCESSIBLE, echecs_consecutifs=0,
                              derniere_verification=maintenant)
            db.add(page)
        page.statut = INACCESSIBLE
        page.echecs_consecutifs = (page.echecs_consecutifs or 0) + 1
        page.derniere_verification = maintenant
        db.flush()
        bilan.inaccessibles += 1
        if page.echecs_consecutifs == settings.veille_seuil_alerte_echecs:
            bilan.alertes.append(url)
            journaliser(db, trace_id=uuid4().hex, evenement="veille_alerte", statut=INACCESSIBLE,
                        details={"url": url, "echecs_consecutifs": page.echecs_consecutifs})
        return INACCESSIBLE

    nouvelle_empreinte = empreinte(texte)
    montants = extraire_montants(texte)

    if page is None:
        page = VeillePage(url=url, empreinte=nouvelle_empreinte, montants=[str(m) for m in montants],
                          statut=NOUVELLE, echecs_consecutifs=0, derniere_verification=maintenant,
                          dernier_changement=maintenant)
        db.add(page)
        statut = NOUVELLE
        bilan.nouvelles += 1
    elif page.empreinte == nouvelle_empreinte:
        statut = INCHANGEE
        bilan.inchangees += 1
    else:
        statut = MODIFIEE
        page.dernier_changement = maintenant
        bilan.modifiees += 1

    page.empreinte = nouvelle_empreinte
    page.montants = [str(m) for m in montants]
    page.statut = statut
    page.echecs_consecutifs = 0
    page.derniere_verification = maintenant
    db.flush()

    # Première visite ou page modifiée : comparer les montants affichés aux tarifs publiés.
    if statut in (NOUVELLE, MODIFIEE) and montants:
        ecarts = divergences_tarifs(db, url, montants)
        for ecart in ecarts:
            bilan.divergences.append(ecart)
            journaliser(db, trace_id=uuid4().hex, evenement="veille_divergence", statut=DIVERGENT,
                        details=ecart)
    return statut


def lancer_veille(db: Session, http_client: httpx.Client | None = None,
                  maintenant: datetime | None = None, delai_s: float | None = None) -> BilanVeille:
    """Un passage complet de veille. Ne modifie jamais le catalogue."""
    maintenant = maintenant or datetime.now(timezone.utc)
    delai_s = settings.veille_delai_requetes_s if delai_s is None else delai_s
    bilan = BilanVeille()
    client = http_client or httpx.Client(timeout=settings.fraicheur_timeout_s,
                                         headers={"User-Agent": USER_AGENT}, follow_redirects=False)
    try:
        for i, url in enumerate(urls_a_surveiller(db)):
            if i and delai_s:
                time.sleep(delai_s)                   # politesse envers les sites officiels
            verifier_page(db, url, client, maintenant, bilan)
            bilan.pages += 1
    finally:
        if http_client is None:
            client.close()

    journaliser(db, trace_id=uuid4().hex, evenement="veille_passage", statut="termine",
                details={k: v for k, v in bilan.__dict__.items() if k != "divergences"}
                | {"divergences": len(bilan.divergences)})
    db.commit()
    logger.info("Veille : %s pages, %s modifiées, %s divergences, %s inaccessibles",
                bilan.pages, bilan.modifiees, len(bilan.divergences), bilan.inaccessibles)
    return bilan