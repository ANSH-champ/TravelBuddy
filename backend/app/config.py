"""Application configuration loaded from environment variables.

Keeping configuration in one module makes it easy to inspect which settings
control TravelBuddy without spreading `os.getenv` calls across the codebase.
API keys are marked `repr=False` so they never appear if Settings is printed
or inspected in a traceback.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Load backend/.env first, then optional project-root .env.
# override=False ensures real environment variables always win over .env files.
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(PROJECT_ROOT / ".env", override=False)

VALID_PROVIDERS = {"auto", "openai", "gemini", "demo"}
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
ResolvedProvider = Literal["openai", "gemini", "demo"]


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_timeout(raw: str | None, default: float = 25.0) -> float:
    try:
        value = float(raw) if raw is not None and raw.strip() != "" else default
    except ValueError:
        value = default
    return max(5.0, min(value, 90.0))


def _parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    default_origins = ("http://127.0.0.1:8000", "http://localhost:8000")
    if not raw or not raw.strip():
        return default_origins
    origins = [
        item.strip().rstrip("/")
        for item in raw.split(",")
        if item.strip() and item.strip() != "*"
    ]
    return tuple(origins) if origins else default_origins


@dataclass(frozen=True)
class Settings:
    app_name: str = "TravelBuddy API"
    app_env: str = "development"
    ai_provider: str = "auto"
    allow_demo_fallback: bool = True
    openai_api_key: str = field(default="", repr=False)
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    ai_timeout_seconds: float = 25.0
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    )

    def resolve_provider(self) -> ResolvedProvider:
        """Return which backend mode will be attempted for requests."""
        requested = self.ai_provider if self.ai_provider in VALID_PROVIDERS else "auto"

        if requested == "demo":
            return "demo"
        if requested == "openai":
            return "openai" if self.openai_api_key else "demo"
        if requested == "gemini":
            return "gemini" if self.gemini_api_key else "demo"

        # auto mode: prefer whichever credential is configured, else demo
        if self.openai_api_key:
            return "openai"
        if self.gemini_api_key:
            return "gemini"
        return "demo"

    def provider_missing_explicit_key(self) -> bool:
        """True when user explicitly forced openai/gemini without a key set."""
        return (
            (self.ai_provider == "openai" and not self.openai_api_key)
            or (self.ai_provider == "gemini" and not self.gemini_api_key)
        )


def load_settings() -> Settings:
    """Build a fresh Settings instance from the current environment."""
    provider = os.getenv("AI_PROVIDER", "auto").strip().lower()
    if provider not in VALID_PROVIDERS:
        provider = "auto"

    openai_base = (
        os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
        or "https://api.openai.com/v1"
    )

    return Settings(
        app_env=os.getenv("APP_ENV", "development").strip() or "development",
        ai_provider=provider,
        allow_demo_fallback=_parse_bool(os.getenv("ALLOW_DEMO_FALLBACK"), default=True),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_base_url=openai_base,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL,
        ai_timeout_seconds=_parse_timeout(os.getenv("AI_TIMEOUT_SECONDS"), default=25.0),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
    )
