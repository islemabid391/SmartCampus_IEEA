from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.services.sync_worker import worker
from app.services.veille_worker import veille_worker

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Démarre le traitement automatique de synchronisation (SA-49) si SYNC_AUTO_ACTIVE=true."""
    if settings.sync_auto_active:
        worker.demarrer()
    if settings.veille_auto_active:          # veille des sites officiels (révision 3, §12.5)
        veille_worker.demarrer()
    yield
    worker.arreter()
    veille_worker.arreter()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
def root():
    return {"message": f"{settings.app_name} is running"}