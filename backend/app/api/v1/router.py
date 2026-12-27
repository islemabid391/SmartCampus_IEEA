
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    health,
    tarifs,
    conditions_admission,
    sessions,
    conversations,
    mes_conversations,
    rattachement,
    chat,
    documents,
    recherche,
    synchronisation,
    preinscriptions,
    configuration_agent,
    veille,
)

# Routeur principal de l'API v1
api_router = APIRouter()

# Health check
api_router.include_router(
    health.router,
    tags=["health"],
)

# Authentification
api_router.include_router(auth.router)

# Gestion et consultation des tarifs
api_router.include_router(tarifs.router)

# Gestion et consultation des conditions d'admission
api_router.include_router(conditions_admission.router)

# Catalogue public : formations, prérequis, frais (SA-86)
from app.api.v1.endpoints import formations
api_router.include_router(formations.router)

# Orientation personnalisée depuis l'interface (SA-87)
from app.api.v1.endpoints import orientation
api_router.include_router(orientation.router)

# Sessions visiteurs (conversation sans compte)
api_router.include_router(sessions.router)

# Conversations et mémoire temporaire
api_router.include_router(conversations.router)

# Rattachement d'une session visiteur à un compte candidat (SA-29)
api_router.include_router(rattachement.router)

# Conversations personnelles
api_router.include_router(mes_conversations.router)

# Chat avec le LLM (SA-36)
api_router.include_router(chat.router)
api_router.include_router(chat.router_candidat)

# Gestion des documents officiels (SA-41 / SA-42)
api_router.include_router(documents.router)

# Base vectorielle : alimentation et recherche de passages (SA-46)
api_router.include_router(recherche.router)

# Synchronisation automatique (SA-49)
api_router.include_router(synchronisation.router)

# Demandes et confirmations de préinscription
api_router.include_router(preinscriptions.router)

# Préinscription du candidat : brouillon, modification, soumission (SA-74)
from app.api.v1.endpoints import mes_preinscriptions
api_router.include_router(mes_preinscriptions.router)
from app.api.v1.endpoints import rendez_vous
api_router.include_router(rendez_vous.router_candidat)
api_router.include_router(rendez_vous.router_responsable)
from app.api.v1.endpoints import actions_agent
api_router.include_router(actions_agent.router)


# Outils métier et sources autorisés pour l'agent (SA-67)
api_router.include_router(configuration_agent.router)

api_router.include_router(veille.router)
# Demandes d'équivalence (SA-70)
from app.api.v1.endpoints import equivalences
api_router.include_router(equivalences.router)

# Responsables : consultation et décision sur les rapports d'équivalence (SA-72)
# (le routeur candidat est déjà inclus ci-dessus : l'inclure deux fois dupliquait ses routes)
api_router.include_router(equivalences.responsable_router)

from app.api.v1.endpoints import banque_entretien
api_router.include_router(banque_entretien.router)

from app.api.v1.endpoints import entretien
api_router.include_router(entretien.router_candidat)
api_router.include_router(entretien.router_responsable)
from app.api.v1.endpoints import evaluation_entretien
api_router.include_router(evaluation_entretien.router_candidat)
api_router.include_router(evaluation_entretien.router_responsable)
# from fastapi import APIRouter
# from app.api.v1.endpoints import auth
# from app.api.v1.endpoints import preinscriptions

# api_router.include_router(preinscriptions.router)
# from app.api.v1.endpoints import (
#     health,
#     tarifs,
#     conditions_admission,
#     sessions,
#     conversations,
# )
# from app.api.v1.endpoints import mes_conversations
# from app.api.v1.endpoints import rattachement

# api_router = APIRouter()





# # Health check
# api_router.include_router(
#     health.router,
#     tags=["health"]
# )

# api_router.include_router(auth.router)

# # Gestion et consultation des tarifs
# api_router.include_router(
#     tarifs.router
# )

# # Gestion et consultation des conditions d'admission
# api_router.include_router(
#     conditions_admission.router
# )


# # from fastapi import APIRouter

# # from app.api.v1.endpoints import health
# # # Pour ajouter un module : crÃƒÂ©er un fichier dans endpoints/,
# # # l'importer ici, puis ajouter une ligne include_router.

# # api_router = APIRouter()
# # api_router.include_router(health.router, tags=["health"])

# # Sessions visiteurs (conversation sans compte)
# api_router.include_router(sessions.router)

# # Conversations et mémoire temporaire
# api_router.include_router(conversations.router)

# # Rattachement d'une session visiteur à un compte candidat (SA-29)
# api_router.include_router(rattachement.router)
# api_router.include_router(mes_conversations.router)

# # Chat avec le LLM (SA-36)
# from app.api.v1.endpoints import chat
# api_router.include_router(chat.router)
# api_router.include_router(chat.router_candidat)


# # Gestion des documents officiels par les responsables (SA-41 / SA-42)
# from app.api.v1.endpoints import documents
# api_router.include_router(documents.router)

# # Base vectorielle : alimentation et recherche de passages (SA-46)
# from app.api.v1.endpoints import recherche
# api_router.include_router(recherche.router)

# # Suivi du traitement automatique de synchronisation (SA-49)
# from app.api.v1.endpoints import synchronisation
# api_router.include_router(synchronisation.router)
