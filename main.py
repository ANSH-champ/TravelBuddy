"""FastAPI entry point for Vercel and local ASGI servers."""

from backend.app.main import app

__all__ = ["app"]
