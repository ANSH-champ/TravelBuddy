"""Distinguish actual generation from configured AI and intentional demo mode."""

import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.check_live import check


TRIP = dict(destination="Jaipur", days=2, budget_inr=15000, trip_type="partner", travelers=2)
ENDPOINT = "/api/v1/itineraries/generate"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-only")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "true")
    with TestClient(create_app()) as client:
        yield client


@pytest.mark.parametrize("status,error,reason", [
    (429, {"type": "insufficient_quota", "code": "credit_balance_exhausted"}, "credit_balance_exhausted"),
    (429, {"type": "insufficient_quota", "code": "project_spend_limit_exceeded"}, "project_spend_limit_exceeded"),
    (429, {"type": "insufficient_quota"}, "insufficient_quota"),
    (429, {"code": "rate_limit_exceeded"}, "rate_limited"),
    (429, {"type": "rate_limit_error"}, "rate_limited"),
    (429, {"code": "private-provider-string"}, "quota_or_rate_limit"),
    (401, {}, "authentication"),
    (503, {}, "provider_error"),
])
def test_configured_ai_with_fallback(configured, status, error, reason):
    provider = httpx.Response(status, json={"error": {**error, "message": "private-provider-string"}})
    assert configured.get("/api/health").json()["active_mode"] == "ai"
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=provider)) as post:
        response = configured.post(ENDPOINT, json=TRIP)
        post.assert_awaited_once()
    assert response.status_code == 200
    assert "private-provider-string" not in response.text
    result = response.json()
    assert result["generation_mode"] == "demo"
    assert result["fallback_used"] is True
    assert result["fallback_reason"] == reason
    assert "demo" in result["notice"].lower()
    assert len(result["days"]) == TRIP["days"]


def test_credit_error_without_fallback(configured, monkeypatch):
    monkeypatch.setenv("ALLOW_DEMO_FALLBACK", "false")
    provider = httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=provider)):
        response = configured.post(ENDPOINT, json=TRIP)
    assert response.status_code == 502
    assert "credits" in response.json()["detail"]
    assert "days" not in response.json()


@pytest.mark.parametrize("provider,reason", [("auto", None), ("demo", None), ("openai", "missing_key"), ("gemini", "missing_key")])
def test_provider_selection_without_keys(configured, monkeypatch, provider, reason):
    monkeypatch.setenv("AI_PROVIDER", provider)
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with patch("httpx.AsyncClient.post") as post:
        response = configured.post(ENDPOINT, json=TRIP)
        post.assert_not_called()
    data = response.json()
    assert data["generation_mode"] == "demo"
    assert data["fallback_used"] == (reason is not None)
    assert data["fallback_reason"] == reason


def test_live_check_rejects_http_200_demo_fallback(configured, capsys):
    denied = httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})
    with patch("httpx.Client", return_value=configured), patch(
        "httpx.AsyncClient.post", new=AsyncMock(return_value=denied)
    ):
        assert check(8000, "ai") == 1
    output = capsys.readouterr().out
    assert "credit_balance_exhausted" in output
    assert "FAIL expected source" in output


def test_live_check_accepts_valid_provider_result(configured):
    days = [
        dict(day=n, title=title, morning="Walk to the fort.", afternoon="Lunch at the market.",
             evening="Watch the sunset.", estimated_cost_inr=4200)
        for n, title in enumerate(["Amber Fort", "Pink City"], start=1)
    ]
    content = json.dumps({"destination": "Jaipur", "days": days})
    accepted = httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    with patch("httpx.Client", return_value=configured), patch(
        "httpx.AsyncClient.post", new=AsyncMock(return_value=accepted)
    ):
        assert check(8000, "ai") == 0


def test_demo_check_does_not_call_configured_provider(configured):
    with patch("httpx.Client", return_value=configured), patch("httpx.AsyncClient.post") as post:
        assert check(8000, "demo") == 1
        post.assert_not_called()
