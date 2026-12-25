"""Automated tests for the TravelBuddy FastAPI backend.

Run from the project root with:
    python -m pytest backend/tests -v
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urljoin

import httpx
import pytest
from fastapi.testclient import TestClient

# Ensure `backend` is importable when running pytest from project root.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.main import create_app  # noqa: E402
from backend.app.services import model_provider  # noqa: E402


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Force deterministic demo mode for tests unless a test overrides it."""
    monkeypatch.setenv("AI_PROVIDER", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "true")
    return TestClient(create_app())


def test_health_endpoint_demo_mode(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["active_mode"] == "demo"
    assert data["configured_provider"] == "none"


def test_serves_frontend_without_exposing_backend_files(client: TestClient) -> None:
    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "TravelBuddy" in index_resp.text

    # Follow all local page assets, including fonts referenced only by CSS.
    assets = set(re.findall(r'(?:href|src)="((?:assets|css|js|images)/[^"]+)"', index_resp.text))
    assert any(path.endswith(".js") for path in assets)
    assert any(path.endswith(".css") for path in assets)
    for path in assets:
        asset = client.get("/" + path)
        assert asset.status_code == 200 and asset.content, path
        if path.endswith(".css"):
            for url in re.findall(r"""url\(["']?(\.\./[^"')]+)""", asset.text):
                resource = client.get(urljoin("/" + path, url))
                assert resource.status_code == 200 and resource.content, url

    # Ensure internal files cannot be read through static mounts.
    secret_attempt = client.get("/backend/.env.example")
    assert secret_attempt.status_code == 404


def test_api_docs_describe_generation_source(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "post" in spec["paths"]["/api/v1/itineraries/generate"]
    response = spec["components"]["schemas"]["ItineraryResponse"]
    assert {"generation_mode", "fallback_used", "fallback_reason"} <= response["properties"].keys()


def test_generate_demo_itinerary_exact_days_and_total(client: TestClient) -> None:
    payload = {
        "destination": "Jaipur",
        "budget_inr": 15000,
        "days": 3,
        "travelers": 2,
        "trip_type": "friends",
        "interests": ["food", "history"],
        "pace": "balanced",
    }
    response = client.post("/api/v1/itineraries/generate", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert data["destination"] == "Jaipur"
    assert len(data["days"]) == 3
    assert [d["day"] for d in data["days"]] == [1, 2, 3]
    assert data["estimated_total_inr"] == sum(d["estimated_cost_inr"] for d in data["days"])
    assert data["generation_mode"] == "demo"
    assert data["fallback_used"] is False
    assert "demo" in data["provider_label"].lower()
    assert any("estimate" in note.lower() for note in data["planning_notes"])


def test_generate_demo_itinerary_unlisted_indian_city(client: TestClient) -> None:
    payload = {
        "destination": "Pondicherry",
        "budget_inr": 25000,
        "days": 5,
        "travelers": 4,
        "trip_type": "family",
        "family_details": {"adults": 2, "children": 1, "seniors": 1},
        "interests": ["nature", "spirituality"],
        "pace": "relaxed",
    }
    response = client.post("/api/v1/itineraries/generate", json=payload)
    assert response.status_code == 200
    data = response.json()

    # Never silently replace missing/unknown city with Goa.
    assert data["destination"] == "Pondicherry"
    assert len(data["days"]) == 5
    assert any("Pondicherry" in d["morning"] for d in data["days"])
    assert any("2 adult(s)" in note for note in data["planning_notes"])


@pytest.mark.parametrize(
    "bad_payload,expected_field",
    [
        (
            {
                "destination": "   ",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 1,
                "trip_type": "solo",
            },
            "destination",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": -500,
                "days": 2,
                "travelers": 1,
                "trip_type": "solo",
            },
            "budget_inr",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 15,
                "travelers": 1,
                "trip_type": "solo",
            },
            "days",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 0,
                "travelers": 1,
                "trip_type": "solo",
            },
            "days",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 3,
                "trip_type": "solo",
            },
            "request",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 1,
                "trip_type": "partner",
            },
            "request",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 2,
                "trip_type": "family",
                "family_details": {"adults": 1, "children": 0, "seniors": 0},
            },
            "request",
        ),
        (
            {
                "destination": "Goa",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 25,
                "trip_type": "friends",
            },
            "travelers",
        ),
    ],
)
def test_validation_rejects_invalid_requests(
    client: TestClient, bad_payload: dict[str, object], expected_field: str
) -> None:
    response = client.post("/api/v1/itineraries/generate", json=bad_payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data
    assert any(err["field"] == expected_field for err in data["errors"])


def test_ai_provider_normalization_and_fenced_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-fake-key-not-real")
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "false")

    mock_model_output = (
        "```json\n"
        + json.dumps(
            {
                "destination": "Udaipur",
                "summary": "A calm two-day lakeside escape.",
                "days": [
                    {
                        "day": 1,
                        "title": "Palace & Lake Views",
                        "morning": "Explore City Palace courtyards.",
                        "afternoon": "Have lunch near Jagdish Temple.",
                        "evening": "Enjoy sunset at Lake Pichola.",
                        "estimated_cost_inr": "5,200",
                    },
                    {
                        "day": 2,
                        "title": "Gardens & Markets",
                        "morning": "Walk through Saheliyon-ki-Bari.",
                        "afternoon": "Browse Hathi Pol crafts.",
                        "evening": "Relaxed dinner by Fateh Sagar.",
                        "estimated_cost_inr": 4100,
                    },
                ],
                "planning_notes": ["Carry comfortable walking shoes."],
            }
        )
        + "\n```"
    )

    fake_response = httpx.Response(
        status_code=200,
        json={"choices": [{"message": {"content": mock_model_output}}]},
    )

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=fake_response)):
        app_client = TestClient(create_app())
        response = app_client.post(
            "/api/v1/itineraries/generate",
            json={
                "destination": "Udaipur",
                "budget_inr": 12000,
                "days": 2,
                "travelers": 2,
                "trip_type": "partner",
                "interests": ["history"],
                "pace": "relaxed",
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["generation_mode"] == "ai"
    assert data["estimated_total_inr"] == 9300
    assert data["budget_status"] == "within_budget"
    assert data["fallback_used"] is False
    # Disclaimer must always be present even if the model omitted it.
    assert any("estimate" in note.lower() for note in data["planning_notes"])


def test_ai_provider_failure_returns_safe_error_when_fallback_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_sentinel = "sk-super-secret-value-do-not-leak"
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", secret_sentinel)
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "false")

    fake_error = httpx.Response(
        status_code=401,
        json={"error": {"message": f"Invalid key {secret_sentinel}"}},
    )

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=fake_error)):
        app_client = TestClient(create_app())
        response = app_client.post(
            "/api/v1/itineraries/generate",
            json={
                "destination": "Jaipur",
                "budget_inr": 15000,
                "days": 2,
                "travelers": 1,
                "trip_type": "solo",
            },
        )

    assert response.status_code == 502
    assert secret_sentinel not in response.text
    assert "rejected" in response.json()["detail"].lower()


def test_ai_provider_failure_falls_back_honestly_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-fake-key")
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "true")

    with patch(
        "httpx.AsyncClient.post",
        new=AsyncMock(side_effect=httpx.ConnectTimeout("timeout")),
    ):
        app_client = TestClient(create_app())
        response = app_client.post(
            "/api/v1/itineraries/generate",
            json={
                "destination": "Varanasi",
                "budget_inr": 10000,
                "days": 2,
                "travelers": 1,
                "trip_type": "solo",
            },
        )

    assert response.status_code == 200
    data = response.json()
    assert data["generation_mode"] == "demo"
    assert data["fallback_used"] is True
    assert "unavailable" in data["notice"].lower()


def test_model_provider_rejects_wrong_day_count() -> None:
    from backend.app.schemas import ItineraryRequest

    req = ItineraryRequest(
        destination="Goa",
        budget_inr=10000,
        days=3,
        travelers=2,
        trip_type="partner",
    )
    bad_json = json.dumps(
        {
            "destination": "Goa",
            "summary": "Only one day returned.",
            "days": [
                {
                    "day": 1,
                    "title": "Beach Day",
                    "morning": "Morning beach walk.",
                    "afternoon": "Coastal lunch.",
                    "evening": "Sunset view.",
                    "estimated_cost_inr": 3000,
                }
            ],
            "planning_notes": [],
        }
    )
    with pytest.raises(model_provider.ModelProviderError):
        model_provider.normalize_ai_payload(bad_json, req, "Test LLM")


def test_cors_does_not_allow_wildcard_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "*")
    wildcard_client = TestClient(create_app())
    preflight = wildcard_client.options(
        "/api/v1/itineraries/generate",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.headers.get("access-control-allow-origin") is None
