"""Offline coverage for the boundary between a provider reply and a trip."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from backend.app.config import Settings
from backend.app.schemas import ItineraryRequest
from backend.app.services.itinerary_generator import generate_itinerary
from backend.app.services.model_provider import ModelProviderError, normalize_ai_payload


TRIP = ItineraryRequest(
    destination="Kochi", budget_inr=5000, days=1, travelers=1, trip_type="solo"
)
DAY = {
    "day": 1,
    "title": "Fort Kochi",
    "morning": "Visit the Chinese fishing nets.",
    "afternoon": "Explore Mattancherry Palace.",
    "evening": "Watch a Kathakali performance.",
    "estimated_cost_inr": 3200,
}


def plan(day: dict) -> str:
    return json.dumps({"destination": "Kochi", "days": [day]})


@pytest.mark.parametrize("field", ["title", "morning", "afternoon", "evening", "estimated_cost_inr"])
def test_cannot_invent_missing_ai_fields(field):
    day = DAY.copy()
    del day[field]
    with pytest.raises(ModelProviderError):
        normalize_ai_payload(plan(day), TRIP, "test")


@pytest.mark.parametrize(
    "value",
    [None, True, -300, "-1,000", "2000 to 3000", "₹2k", "3,4", float("nan"), float("inf"), 2**53],
)
def test_invalid_cost_is_not_replaced_with_the_budget(value):
    with pytest.raises(ModelProviderError):
        normalize_ai_payload(plan({**DAY, "estimated_cost_inr": value}), TRIP, "test")


@pytest.mark.parametrize("value", ["₹1,23,456", "INR 123,456", "123456.00", 123456])
def test_valid_rupee_formats(value):
    result = normalize_ai_payload(plan({**DAY, "estimated_cost_inr": value}), TRIP, "test")
    assert result.estimated_total_inr == 123456


@pytest.mark.parametrize("provider", ["openai", "gemini"])
@pytest.mark.parametrize(
    "reply", [None, plan({}), plan({**DAY, "afternoon": "?"})],
    ids=["null", "empty-day", "short-activity"],
)
@pytest.mark.parametrize("fallback", [True, False])
def test_bad_reply_obeys_fallback_policy(provider, reply, fallback):
    settings = Settings(
        ai_provider=provider, openai_api_key="fake", gemini_api_key="fake",
        allow_demo_fallback=fallback,
    )
    envelope = (
        {"choices": [{"message": {"content": reply}}]} if provider == "openai"
        else {"candidates": [{"content": {"parts": [{"text": reply}]}}]}
    )
    response = httpx.Response(200, json=envelope)
    with patch("httpx.AsyncClient") as client:
        post = AsyncMock(return_value=response)
        client.return_value.__aenter__.return_value.post = post
        if fallback:
            result = asyncio.run(generate_itinerary(TRIP, settings))
            assert result.generation_mode == "demo"
            assert result.fallback_used
        else:
            with pytest.raises(ModelProviderError):
                asyncio.run(generate_itinerary(TRIP, settings))
        post.assert_awaited_once()


def test_gemini_combines_answer_parts_without_thoughts():
    answer = plan(DAY)
    parts = [{"thought": True, "text": "internal"}, {"text": answer[:25]}, {"text": answer[25:]}]
    response = httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})
    settings = Settings(ai_provider="gemini", gemini_api_key="fake", allow_demo_fallback=False)
    with patch("httpx.AsyncClient") as client:
        client.return_value.__aenter__.return_value.post = AsyncMock(return_value=response)
        result = asyncio.run(generate_itinerary(TRIP, settings))
    assert result.generation_mode == "ai"
    assert result.fallback_used is False
    assert result.days[0].morning == DAY["morning"]
    assert result.estimated_total_inr == DAY["estimated_cost_inr"]
