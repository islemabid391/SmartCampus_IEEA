from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SmartCampus AI API"
    environment: str = "development"
    cors_origins: list[str] = ["http://localhost:3000"]
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/smartcampus"

    # --- Sessions visiteurs (conversation sans compte) ---
    session_ttl_minutes: int = 120          # durÃ©e de validitÃ© d'une session
    session_max_messages: int = 50          # messages "user" max par session
    session_max_conversations: int = 3      # conversations max par session
    
    # --- Authentification ---
    jwt_secret_key: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # --- Mémoire temporaire des conversations ---
    memoire_ttl_minutes: int = 60           # durée de vie d'un message (plafonnée par la session)
    memoire_max_messages_stockes: int = 100  # messages gardés par conversation
    memoire_fenetre_messages: int = 10      # derniers messages donnés à l'IA
    candidat_max_messages_jour: int = 100   # questions par jour d'un candidat connecté
    memoire_max_caracteres: int = 2000      # taille max d'un message conservé
    memoire_max_caracteres_contexte: int = 6000  # taille totale de l'historique donné à l'IA

    # --- LLM (API compatible OpenAI : Groq, OpenRouter, Ollama...) ---
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:7b"  # modèle retenu en SA-33 
    llm_api_key: SecretStr | None = None         # jamais affichée ni journalisée
    llm_timeout_secondes: float = 120         # délai maximal d'une requête
    llm_max_tokens: int = 1500                   # recommandation du rapport SA-33
    llm_temperature: float = 0.2
    llm_mode_json: bool = True     # sorties structurées (classifieur, sélecteur, besoins) : JSON garanti
    llm_max_retries: int = 2                     # nouvelles tentatives (timeout, 5xx, réseau)

        # --- Documents officiels (SA-41 / SA-42) ---
    documents_dossier: str = "storage/documents"   # dossier des fichiers importés
    documents_taille_max_mo: int = 20              # taille maximale d'un fichier
    documents_formats: list[str] = ["pdf", "docx", "txt"]
    
        # --- Embeddings des passages (SA-45) : API compatible OpenAI (Ollama par défaut) ---
    embedding_base_url: str = "http://localhost:11434/v1"
    embedding_model: str = "bge-m3"            # multilingue (fr, ar, en), 1024 dimensions
    embedding_dimension: int = 1024            # doit correspondre au modèle
    embedding_api_key: SecretStr | None = None  # inutile avec Ollama
    embedding_taille_lot: int = 16             # textes envoyés par requête
    embedding_timeout_secondes: float = 120
    embedding_max_retries: int = 2
    
        # --- Base vectorielle et recherche (SA-46) ---
    rag_nb_resultats: int = 5                  # passages renvoyés par recherche
    rag_score_min: float = 0.0                 # similarité minimale (0 à 1) ; 0 = pas de seuil
    rag_max_caracteres: int = 2200             # SA-58 : taille maximale des extraits mis dans le prompt
    indexation_max_tentatives: int = 3         # une tâche en échec est retentée jusqu'à ce nombre
    # --- Agent : router niveau 2 et boucle ReAct bornée (architecture révision 2) ---
    agent_react_actif: bool = True             # False : toujours le mode direct (1 outil)
    agent_besoins_llm_actif: bool = True       # LLM en secours pour détecter les besoins (router niveau 2)
    agent_react_max_etapes: int = 3            # étapes maximales de la boucle
    agent_react_timeout_s: float = 45          # au-delà, réponse avec les observations obtenues

    # --- RAG correctif (architecture §5.5) : seuil calibré par l'évaluation SA-58 ---
    rag_correctif_actif: bool = True           # False : RAG classique, sans correction
    rag_seuil_suffisance: float = 0.45         # meilleur passage sous ce score = RAG insuffisant
    
    # --- Vérification de fraîcheur des tarifs (architecture révision 3, §7.5) ---
    fraicheur_active: bool = True              # False : aucune lecture des sites officiels
    fraicheur_jours: int = 30                  # tarif collecté depuis plus longtemps = à revérifier
    fraicheur_timeout_s: float = 8             # délai maximal de lecture d'une page
    fraicheur_cache_heures: int = 24           # une page n'est relue qu'une fois par jour
    fraicheur_domaines: list[str] = ["iit.tn", "isb.tn", "isa.tn"]   # liste blanche
    
    # --- Veille des sites officiels (architecture révision 3, §12.5) ---
    veille_auto_active: bool = False           # True : le serveur lance la veille tout seul
    veille_intervalle_heures: float = 24       # une veille par jour
    veille_delai_requetes_s: float = 2         # politesse : pause entre deux pages
    veille_seuil_alerte_echecs: int = 3        # page inaccessible N fois de suite : alerte
    
    # --- Entretien intelligent (SA-79) ---
    entretien_nb_questions: int = 6            # questions posées par entretien
    entretien_generation_active: bool = True   # l'IA complète la banque si une difficulté manque
    entretien_evaluation_llm_active: bool = True   # notes par critère des réponses ouvertes (SA-80)
    
    # --- Traitement automatique en arrière-plan (SA-49) ---
    sync_auto_active: bool = False             # True : le serveur traite les tâches tout seul
    sync_intervalle_secondes: float = 10       # pause entre deux passages du worker
    sync_taille_lot: int = 10                  # tâches traitées par passage
    sync_delai_blocage_secondes: int = 900     # une tâche « en_cours » plus longue est considérée bloquée
    sync_delai_reprise_secondes: int = 30      # SA-50 : attente avant de retenter un échec (doublée à chaque échec)
    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()