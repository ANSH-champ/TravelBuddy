"""FastAPI entrypoint for TravelBuddy.

Serves:
- GET  /api/health
- POST /api/v1/itineraries/generate
- Interactive OpenAPI docs at /docs
- The existing HTML/CSS/JS frontend at / (only exposing safe public folders)
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import PROJECT_ROOT, load_settings
from .routes.itineraries import router as itineraries_router
from .schemas import HealthResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("travelbuddy.app")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = load_settings()

    app = FastAPI(
        title="TravelBuddy API",
        version="1.0.0",
        description=(
            "Backend API for TravelBuddy, an India trip planner. "
            "Supports a hosted LLM API when configured via environment variables "
            "and a clearly labeled rule-based demo mode when offline or unconfigured."
        ),
    )

    # Restrict CORS to explicit origins (never wildcard '*').
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return clear, field-level validation messages for the frontend."""
        field_errors: list[dict[str, str]] = []
        for err in exc.errors():
            loc_parts = [str(part) for part in err.get("loc", []) if part != "body"]
            field_name = ".".join(loc_parts) if loc_parts else "request"
            raw_msg = str(err.get("msg", "Invalid input."))
            # Remove Pydantic's "Value error, " prefix for friendlier user copy.
            clean_msg = raw_msg.removeprefix("Value error, ").strip()
            field_errors.append({"field": field_name, "message": clean_msg})

        summary = (
            field_errors[0]["message"]
            if field_errors
            else "Please check the highlighted trip details and try again."
        )
        return JSONResponse(
            status_code=422,
            content={"detail": summary, "errors": field_errors},
        )

    @app.get("/api/health", response_model=HealthResponse, tags=["System"])
    async def health_check() -> HealthResponse:
        current = load_settings()
        resolved = current.resolve_provider()
        return HealthResponse(
            status="ok",
            service="TravelBuddy API",
            active_mode="demo" if resolved == "demo" else "ai",
            configured_provider="none" if resolved == "demo" else resolved,
            fallback_enabled=current.allow_demo_fallback,
        )

    app.include_router(itineraries_router)

    # Mount only public frontend directories so backend/.env and source code are never exposed.
    for folder_name in ("css", "js", "images", "assets"):
        folder_path: Path = PROJECT_ROOT / folder_name
        if folder_path.is_dir():
            app.mount(
                f"/{folder_name}",
                StaticFiles(directory=str(folder_path)),
                name=folder_name,
            )

    index_file = PROJECT_ROOT / "index.html"

    @app.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/index.html", include_in_schema=False)
    async def serve_index_html() -> FileResponse:
        return FileResponse(index_file)

    return app


app = create_app()
