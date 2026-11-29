"""Settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _list(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql+psycopg://decisionai:decisionai@localhost:5432/decisionai")
    secret_key: str = os.getenv("SECRET_KEY", "change-me-in-production")
    token_hours: int = int(os.getenv("TOKEN_HOURS", "12"))
    cors_origins: list[str] = field(default_factory=lambda: _list(os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080")))
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    run_backtest: bool = os.getenv("RUN_BACKTEST", "1") == "1"


settings = Settings()
