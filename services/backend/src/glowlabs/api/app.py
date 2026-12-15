"""FastAPI application factory.

    python -m glowlabs.api.app        # serves on GLOWLABS_API_HOST:PORT (loopback)
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import Engine, text

from glowlabs import __version__
from glowlabs.api import (
    ratelimit,
    routes_assets,
    routes_auth,
    routes_brands,
    routes_budgets,
    routes_conversations,
    routes_goals,
    routes_instagram,
    routes_instagram_history,
    routes_instagram_link,
    routes_instagram_replacement,
    routes_jobs,
    routes_members,
)
from glowlabs.api.errors import install_error_handlers
from glowlabs.api.schemas_out import Health
from glowlabs.config import Settings, get_settings
from glowlabs.db.engine import make_engine
from glowlabs.storage.local import LocalAssetStore


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or get_settings()
    owns_engine = engine is None
    engine = engine or make_engine(settings, "app")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        if owns_engine:
            engine.dispose()

    app = FastAPI(
        title="GlowLabs API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.store = LocalAssetStore(settings.storage_path)
    app.state.login_throttle = routes_auth.LoginThrottle()
    app.state.password_throttle = routes_auth.LoginThrottle()

    install_error_handlers(app)
    ratelimit.install(app)
    app.include_router(routes_auth.router)
    app.include_router(routes_brands.router)
    app.include_router(routes_goals.router)
    app.include_router(routes_goals.rules_router)
    app.include_router(routes_jobs.router)
    app.include_router(routes_conversations.router)
    app.include_router(routes_instagram.router)
    app.include_router(routes_instagram.callback_router)
    app.include_router(routes_instagram_link.router)
    app.include_router(routes_instagram_link.public_router)
    app.include_router(routes_instagram_history.router)
    app.include_router(routes_instagram_replacement.router)
    app.include_router(routes_budgets.router)
    app.include_router(routes_assets.router)
    app.include_router(routes_members.router)
    app.include_router(routes_members.public_router)

    @app.get("/api/v1/health", tags=["system"], response_model=Health)
    def health() -> dict:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": __version__}

    return app


def main() -> None:
    import uvicorn

    settings = get_settings()
    # Refuse to serve against a schema this code does not understand. Read-only,
    # as the restricted application role; nothing is migrated from here.
    from glowlabs.db.schema_check import require_compatible

    require_compatible(settings, role="app")
    uvicorn.run(create_app(settings), host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
