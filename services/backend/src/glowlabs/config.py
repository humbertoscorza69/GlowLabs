"""Environment-driven settings. Values come from the process environment or the
repository-root ``.env`` file; nothing here is a secret default."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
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

    seed_password: str = ""

    @field_validator("api_host")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        # Exposing the API beyond loopback needs an explicit, separately
        # authorized change (remote access is out of scope for VS-01).
        if value not in LOOPBACK_HOSTS:
            raise ValueError("GLOWLABS_API_HOST must be a loopback address")
        return value

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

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
