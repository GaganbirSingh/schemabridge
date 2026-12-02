"""Settings come from environment variables (12-factor style)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


ON_VERCEL = bool(os.getenv("VERCEL"))
# Vercel's file system is read-only except /tmp; a real deployment should set DATABASE_URL (Neon Postgres)
_DEFAULT_DB = "sqlite:////tmp/schemabridge.db" if ON_VERCEL else f"sqlite:///{BASE_DIR / 'schemabridge.db'}"


@dataclass(frozen=True)
class Settings:
    env: str = os.getenv("SB_ENV", "production" if ON_VERCEL else "development")
    database_url: str = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or _DEFAULT_DB
    master_key: str = os.getenv("SB_MASTER_KEY", "")
    cookie_secure: bool = _bool("SB_COOKIE_SECURE", True)
    allowed_origins: tuple[str, ...] = tuple(o.strip() for o in os.getenv("SB_ALLOWED_ORIGINS", "").split(",") if o.strip())
    session_hours: int = int(os.getenv("SB_SESSION_HOURS", "8"))
    retention_days: int = int(os.getenv("SB_RETENTION_DAYS", "30"))
    max_upload_mb: float = float(os.getenv("SB_MAX_UPLOAD_MB", "2"))  # Vercel caps request bodies at 4.5 MB
    max_rows: int = int(os.getenv("SB_MAX_ROWS", "5000"))
    max_columns: int = int(os.getenv("SB_MAX_COLUMNS", "150"))
    frontend_dist: Path = Path(os.getenv("SB_FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist")))
    https: bool = _bool("SB_HTTPS", ON_VERCEL)
    cron_secret: str = os.getenv("CRON_SECRET", "")
    serverless: bool = ON_VERCEL
    rate_limit: bool = _bool("SB_RATE_LIMIT", True)

    @property
    def is_production(self) -> bool:
        return self.env == "production"


settings = Settings()
