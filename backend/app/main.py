"""SevaSaathi API entrypoint."""

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.health import router as health_router
from app.core.config import Settings, get_settings
from app.db.session import build_engine, build_sessionmaker
from app.modules.browser_worker.profiles import default_profile_root
from app.modules.browser_worker.router import router as browser_router
from app.modules.consent.router import router as consent_router
from app.modules.conversation.router import router as conversation_router
from app.modules.documents.router import router as document_router
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.router import router as identity_router
from app.modules.journeys.router import router as journey_router
from app.modules.registry.router import router as registry_router


def create_app(settings: Settings | None = None) -> FastAPI:
    active = settings if settings is not None else get_settings()
    engine = build_engine(active.database_url.get_secret_value())
    app = FastAPI(title="SevaSaathi", version="0.1.0")
    app.state.settings = active
    app.state.engine = engine
    app.state.sessionmaker = build_sessionmaker(engine)
    app.state.password_hasher = PasswordHasher(active.password_rounds)
    app.state.browser_profile_root = default_profile_root()
    app.include_router(health_router)
    app.include_router(identity_router)
    app.include_router(journey_router)
    app.include_router(consent_router)
    app.include_router(document_router)
    app.include_router(registry_router)
    app.include_router(conversation_router)
    app.include_router(browser_router)
    register_exception_handlers(app)
    return app


app = create_app()
