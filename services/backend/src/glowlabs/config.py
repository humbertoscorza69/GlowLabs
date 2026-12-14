"""Environment-driven settings. Values come from the process environment or the
repository-root ``.env`` file; nothing here is a secret default."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

REPO_ROOT = Path(__file__).resolve().parents[4]

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GLOWLABS_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_host: str = "127.0.0.1"
    db_port: int = 55432
    db_name: str = "glowlabs"
    db_admin_user: str = "postgres"
    db_admin_password: str = ""
    db_migrator_password: str = ""
    db_app_password: str = ""
    db_worker_password: str = ""

    api_host: str = "127.0.0.1"
    api_port: int = 8100
    allowed_origins: str = "http://127.0.0.1:3100,http://localhost:3100"

    session_ttl_hours: int = 12
    cookie_secure: bool = False

    worker_lease_seconds: int = 30
    worker_poll_seconds: float = 1.0
    job_attempt_timeout_seconds: int = 120
    job_retry_base_seconds: float = 2.0
    snapshot_step_delay_ms: int = 0

    # AI provider for provider-backed job kinds. Unset: such jobs are refused.
    # The only accepted value is "fake" (deterministic, offline, synthetic).
    ai_provider: str | None = None

    # Instagram connection through Meta (docs/instagram.md). Unset: connecting
    # is refused. "mock": a built-in stand-in for Meta, for tests and demos;
    # nothing leaves this machine. "live": Meta's Unified Login (Facebook
    # Login for Business with a configuration); needs every value below.
    meta_mode: str | None = None
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_config_id: str = ""
    # Exactly the Redirect URL saved in the Meta login configuration.
    meta_redirect_uri: str = ""
    meta_graph_version: str = "v27.0"
    # 32 random bytes, base64. Encrypts stored access tokens. Losing it means
    # every connection must be authorized again.
    meta_token_key: str = ""
    # Where the browser is sent after the callback. Defaults to the first
    # allowed origin.
    public_base_url: str = ""
    # Historical import (docs/instagram.md): most media one run may read
    # before it pauses, media asked for per page, and the attempt timeout of
    # the import job (it reads page after page, so it gets its own).
    instagram_import_max_items: int = 2000
    instagram_import_page_size: int = 25
    instagram_history_attempt_timeout_seconds: int = 1800

    # How long an invitation link stays usable (1 hour to 30 days).
    invitation_ttl_hours: int = 72

    seed_password: str = ""

    # Asset storage. Relative paths are resolved from the repository root.
    storage_root: str = ".local/storage"
    upload_max_bytes: int = 200 * 1024 * 1024

    @field_validator("api_host")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        # Exposing the API beyond loopback needs an explicit, separately
        # authorized change (remote access is out of scope for VS-01).
        if value not in LOOPBACK_HOSTS:
            raise ValueError("GLOWLABS_API_HOST must be a loopback address")
        return value

    @field_validator("ai_provider")
    @classmethod
    def _known_provider(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value not in (None, "fake"):
            raise ValueError('GLOWLABS_AI_PROVIDER must be unset or "fake"')
        return value

    @field_validator("meta_mode")
    @classmethod
    def _known_meta_mode(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value not in (None, "mock", "live"):
            raise ValueError('GLOWLABS_META_MODE must be unset, "mock" or "live"')
        return value

    @model_validator(mode="after")
    def _meta_complete(self) -> "Settings":
        if self.meta_mode is None:
            return self
        from glowlabs.integrations.meta.crypto import key_problem

        problem = key_problem(self.meta_token_key)
        if problem:
            raise ValueError(f"GLOWLABS_META_TOKEN_KEY: {problem}")
        if self.meta_mode == "live":
            missing = [
                name for name in ("meta_app_id", "meta_app_secret", "meta_config_id", "meta_redirect_uri")
                if not getattr(self, name).strip()
            ]
            if missing:
                raise ValueError("GLOWLABS_META_MODE=live needs " + ", ".join(
                    "GLOWLABS_" + name.upper() for name in missing))
            if not self.meta_redirect_uri.startswith("https://"):
                raise ValueError("GLOWLABS_META_REDIRECT_URI must be an https:// address")
            if not self.meta_graph_version.startswith("v"):
                raise ValueError("GLOWLABS_META_GRAPH_VERSION must look like v27.0")
        return self

    @field_validator("invitation_ttl_hours")
    @classmethod
    def _ttl_range(cls, value: int) -> int:
        if not 1 <= value <= 720:
            raise ValueError("GLOWLABS_INVITATION_TTL_HOURS must be between 1 and 720")
        return value

    @model_validator(mode="after")
    def _import_bounds(self) -> "Settings":
        if not 1 <= self.instagram_import_max_items <= 10000:
            raise ValueError("GLOWLABS_INSTAGRAM_IMPORT_MAX_ITEMS must be between 1 and 10000")
        if not 1 <= self.instagram_import_page_size <= 100:
            raise ValueError("GLOWLABS_INSTAGRAM_IMPORT_PAGE_SIZE must be between 1 and 100")
        if self.instagram_history_attempt_timeout_seconds < 1:
            raise ValueError("GLOWLABS_INSTAGRAM_HISTORY_ATTEMPT_TIMEOUT_SECONDS must be positive")
        return self

    @field_validator("upload_max_bytes")
    @classmethod
    def _positive_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("GLOWLABS_UPLOAD_MAX_BYTES must be positive")
        return value

    @property
    def storage_path(self) -> Path:
        """Absolute storage root. Never inside a directory the web server
        publishes: uploads are only ever served through the authorized API."""
        path = Path(self.storage_root)
        path = path if path.is_absolute() else REPO_ROOT / path
        path = Path(os.path.abspath(path))
        web = REPO_ROOT / "apps"
        if path == web or web in path.parents:
            raise ValueError("GLOWLABS_STORAGE_ROOT must not be inside the web application")
        return path

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def web_base_url(self) -> str:
        return (self.public_base_url.strip() or self.origins[0]).rstrip("/")

    @property
    def meta_callback_url(self) -> str:
        """The redirect address given to Meta. Live: the configured one, as
        registered. Mock: this installation's own callback."""
        if self.meta_mode == "live":
            return self.meta_redirect_uri
        return self.web_base_url + "/api/v1/meta/oauth/callback"

    def db_url(self, role: str, database: str | None = None) -> URL:
        users = {
            "admin": (self.db_admin_user, self.db_admin_password),
            "migrator": ("glowlabs_migrator", self.db_migrator_password),
            "app": ("glowlabs_app", self.db_app_password),
            "worker": ("glowlabs_worker", self.db_worker_password),
        }
        user, password = users[role]
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password,
            host=self.db_host,
            port=self.db_port,
            database=database or self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
