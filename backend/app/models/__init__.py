
"""Chargement centralisé des modèles SQLAlchemy."""

from app.models.catalogue import *  # noqa: F401,F403

from app.models import catalogue  # noqa: F401
from app.models import utilisateur  # noqa: F401
from app.models import document  # noqa: F401
from app.models import confirmation_preinscription  # noqa: F401
from app.models import journal_action  # noqa: F401
from app.models import configuration_agent  # noqa: F401
from app.models import veille  # noqa: F401
from app.models import action_agent  # noqa: F401
from app.models import entretien  # noqa: F401
from app.models import session_entretien  # noqa: F401
from app.models import evaluation_entretien  # noqa: F401