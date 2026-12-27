"""Envoi d'une question à l'assistant (LLM) dans une conversation."""

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, get_db, require_candidat
from app.core.config import settings
from app.models.utilisateur import Conversation, SessionVisiteur, Utilisateur
from app.schemas.conversation import ChatRequest, ChatResponse, SourceReponse
from app.services import action_agent_service, llm_service
from app.services.chat_service import repondre_avec_rag
from app.services.memoire_service import get_conversation_de_session
from app.services.quota_service import verifier_quota_candidat
from app.services.recherche_service import PassageTrouve

router = APIRouter(prefix="/conversations", tags=["Chat (LLM)"])
router_candidat = APIRouter(prefix="/me/conversations", tags=["Chat (LLM)"])

MESSAGE_SANS_SOURCE_FIABLE = (
    "Je n'ai pas trouvé de source officielle fiable pour vérifier cette information ici. "
    "Je vous invite à la confirmer auprès de l'administration de l'établissement concerné "
    "(IIT, ISA ou ISB)."
)


def _question(data: ChatRequest) -> str:
    question = data.contenu.strip()[: settings.memoire_max_caracteres]
    if not question:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Le message est vide.")
    return question


def _formater_sources(passages: list[PassageTrouve]) -> list[SourceReponse]:
    """Convertit les passages retrouvés en objets SourceReponse dédupliqués."""
    sources: list[SourceReponse] = []
    vues: set[tuple] = set()

    for passage in passages or []:
        src = passage.source or {}
        citation = (
            src.get("citation")
            or src.get("titre_document")
            or "Document officiel"
        )
        titre = src.get("titre_document") or citation
        cle = (
            src.get("document_id"),
            src.get("version_id"),
            src.get("page_debut"),
            src.get("page_fin"),
            citation,
        )
        if cle in vues:
            continue
        vues.add(cle)

        sources.append(
            SourceReponse(
                document_id=src.get("document_id"),
                titre_document=titre,
                type_document=src.get("type_document"),
                version_id=src.get("version_id"),
                numero_version=src.get("numero_version"),
                nom_fichier=src.get("nom_fichier"),
                page_debut=src.get("page_debut"),
                page_fin=src.get("page_fin"),
                section=src.get("section"),
                citation=citation,
                score=float(passage.score),
            )
        )

    return sources


def _nettoyer_reponse_si_possible(texte: str) -> str:
    """Applique le garde-fou libellés ISA si disponible dans chat_service."""
    try:
        from app.services import chat_service as _chat_service

        fn = getattr(_chat_service, "nettoyer_libelles_etablissements", None)
        if callable(fn):
            return fn(texte)
    except Exception:
        pass
    return texte


def _normaliser_reponse_sans_source(
    db: Session,
    reponse,
    passages: list[PassageTrouve],
    donnees_officielles: bool = False,
    source_requise: bool = True,
    force_absence_source: bool = False,
) -> None:
    """Garantit une mention explicite d'absence de source vérifiée quand aucune source n'est usable."""
    contenu_initial = (reponse.contenu or "").strip()
    contenu_nettoye = _nettoyer_reponse_si_possible(contenu_initial)
    if contenu_nettoye != contenu_initial:
        reponse.contenu = contenu_nettoye
        db.flush()

    if not source_requise and not force_absence_source:
        return

    contenu = (reponse.contenu or "").strip()
    contenu_lower = contenu.lower()
    indices_absence = (
        "pas trouvé de source officielle fiable",
        "pas disponible",
        "non disponible",
        "pas vérifié",
        "non vérifié",
        "n'ai pas",
        "aucune information",
        "aucune source",
        "source officielle",
        "confirmer auprès de l'administration",
        "contacter l'administration",
        "administration de l'iit",
        "administration de l'isa",
        "administration de l'isb",
    )

    if force_absence_source or (not passages and not donnees_officielles):
        if not contenu:
            reponse.contenu = MESSAGE_SANS_SOURCE_FIABLE
            db.flush()
        elif not any(indice in contenu_lower for indice in indices_absence):
            reponse.contenu = f"{contenu}\n\n{MESSAGE_SANS_SOURCE_FIABLE}"
            db.flush()


def _action_en_attente(db: Session, conversation: Conversation) -> dict | None:
    """SA-76 : démarche dont le récapitulatif attend la confirmation du candidat (jamais bloquant)."""
    utilisateur_id = getattr(conversation, "utilisateur_id", None)
    if utilisateur_id is None:
        return None
    try:
        a = action_agent_service.action_a_confirmer(db, utilisateur_id, conversation.id)
        if a is None:
            return None
        return {
            "action_id": a.id,
            "type_action": a.type_action,
            "expire_le": a.date_expiration.isoformat(),
            "confirmer": f"/api/v1/me/actions/{a.id}/confirmer",
            "annuler": f"/api/v1/me/actions/{a.id}/annuler",
        }
    except Exception:
        return None


def _repondre(db, conversation, data, session=None) -> ChatResponse:
    """Appelle le LLM avec contexte RAG et renvoie la réponse accompagnée de ses sources."""
    try:
        reponse, resultat, passages = repondre_avec_rag(
            db, conversation, _question(data), data.langue, session
        )
    except llm_service.LLMError as erreur:
        raise HTTPException(erreur.status_code, erreur.message)

    donnees_officielles = bool(getattr(resultat, "donnees_officielles", False))
    source_requise_brute = getattr(resultat, "source_requise", True)
    source_requise = (
        True
        if (not passages and source_requise_brute is False)
        else bool(source_requise_brute)
    )

    sources = (
        _formater_sources(passages)
        if (passages and source_requise)
        else []
    )
    source_fiable_trouvee = len(sources) > 0

    _normaliser_reponse_sans_source(
        db,
        reponse,
        passages,
        donnees_officielles=donnees_officielles,
        source_requise=source_requise,
        force_absence_source=(source_requise and not source_fiable_trouvee),
    )

    return ChatResponse(
        reponse=reponse,
        modele=resultat.modele,
        duree_ms=resultat.duree_ms,
        tronquee=resultat.tronquee,
        sources=sources,
        source_fiable_trouvee=source_fiable_trouvee,
        action_en_attente=_action_en_attente(db, conversation),
    )


@router.post(
    "/{conversation_id}/chat",
    response_model=ChatResponse,
    summary="Poser une question à l'assistant (visiteur)",
)
def chat(
    data: ChatRequest,
    conversation_id: int = Path(gt=0),
    session: SessionVisiteur = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    """Visiteur avec session.

- 401 session invalide, 404 conversation inconnue, 429 quota de messages atteint ;
- 503 / 504 / 502 si le service d'IA est indisponible, trop lent ou renvoie une erreur ;
- la question et la réponse ne sont enregistrées qu'en cas de succès : en cas d'erreur,
      le visiteur peut renvoyer la même question sans doublon ni quota consommé.
    """
    conversation = get_conversation_de_session(db, session, conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
    return _repondre(db, conversation, data, session)


@router_candidat.post(
    "/{conversation_id}/chat",
    response_model=ChatResponse,
    summary="Continuer une de mes conversations avec l'assistant (candidat connecté)",
)
def chat_candidat(
    data: ChatRequest,
    conversation_id: int = Path(gt=0),
    utilisateur: Utilisateur = Depends(require_candidat),
    db: Session = Depends(get_db),
):
    """Candidat connecté : chaque conversation garde son propre contexte et sa propre mémoire.

    404 si la conversation n'est pas la sienne ; 429 si la limite quotidienne est atteinte.
    """
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.utilisateur_id == utilisateur.id,  # jamais celle d'un autre
        )
    )
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
    verifier_quota_candidat(db, utilisateur.id)
    return _repondre(db, conversation, data)
