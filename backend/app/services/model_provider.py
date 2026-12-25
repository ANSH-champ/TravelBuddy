"""Vendor-isolated client for calling hosted language model APIs.

Why separate this module from `itinerary_generator.py`?
- The rest of the app never depends on one LLM vendor's request/response format.
- Swapping providers (OpenAI, Gemini, Groq, OpenRouter, Ollama) only touches this file.
- All responses are parsed, checked, and normalized into `ItineraryResponse`
  before reaching the frontend.

NOTE: This module does NOT train a model; it sends structured prompts to a
hosted LLM API when credentials are configured in environment variables.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx
from pydantic import ValidationError

from ..config import Settings
from ..schemas import (
    DayPlan,
    FallbackReason,
    ItineraryRequest,
    ItineraryResponse,
    compute_budget_status,
)

logger = logging.getLogger("travelbuddy.model_provider")

ESTIMATE_DISCLAIMER = (
    "All costs are rough estimates in INR and may change; confirm transport, stay, "
    "and ticket prices before booking."
)
LIVE_INFO_DISCLAIMER = (
    "Verify current opening hours, local advisories, weather, and seasonal access "
    "from official sources before travelling."
)


class ModelProviderError(Exception):
    """Safe error carrying a user-friendly message without leaking internals."""

    def __init__(
        self, user_message: str, log_detail: str = "", *, reason: FallbackReason = "provider_error"
    ) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.log_detail = log_detail
        self.reason = reason


def _limit_error(response: httpx.Response) -> ModelProviderError:
    """Distinguish billing limits from temporary throttling without echoing provider text."""
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    kind = error.get("type") if isinstance(error, dict) else None
    reason: FallbackReason
    if code in (
        "credit_balance_exhausted", "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded", "api_key_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
    ):
        reason = code
        message = "The AI service has reached its spending or usage limit."
        if code == "credit_balance_exhausted":
            message = "The AI service has run out of API credits."
    elif code in ("rate_limit_exceeded", "slow_down") or kind == "rate_limit_error":
        reason = "rate_limited"
        message = "The AI service is receiving too many requests. Please try again later."
    elif code == "insufficient_quota" or kind == "insufficient_quota":
        reason = "insufficient_quota"
        message = "The AI service has no available API quota."
    else:
        reason = "quota_or_rate_limit"
        message = "The AI service has reached a quota or request limit."
    return ModelProviderError(message, log_detail=f"http_429 reason={reason}", reason=reason)


def build_prompt(request: ItineraryRequest) -> tuple[str, str]:
    """Build system and user prompts asking for strict JSON itinerary output."""
    system_prompt = (
        "You are TravelBuddy, a thoughtful India travel itinerary planner. "
        "Return ONLY a single valid JSON object (no markdown fences, no commentary). "
        "Use this exact JSON structure:\n"
        "{\n"
        '  "destination": "string",\n'
        '  "summary": "1-2 sentence overview tailored to the traveler",\n'
        '  "days": [\n'
        "    {\n"
        '      "day": 1,\n'
        '      "title": "Short catchy day theme (3-6 words)",\n'
        '      "morning": "Practical morning activity suggestion",\n'
        '      "afternoon": "Practical afternoon activity and meal suggestion",\n'
        '      "evening": "Practical evening activity suggestion",\n'
        '      "estimated_cost_inr": 4500\n'
        "    }\n"
        "  ],\n"
        '  "planning_notes": ["Short practical tip 1", "Short practical tip 2"]\n'
        "}\n"
        "Rules:\n"
        "- Include the EXACT number of days requested, numbered sequentially from 1.\n"
        "- estimated_cost_inr must be a realistic whole-number INR estimate for the ENTIRE group for that day (local stay, food, local transit, sightseeing).\n"
        "- Do NOT claim live prices, guaranteed availability, exact current opening hours, or real-time weather/travel conditions.\n"
        "- Clearly frame budgets and prices as rough estimates.\n"
        "- Respect traveler type, pace, interests, and any family age breakdown (children/seniors).\n"
        "- Focus on practical, geographically sensible day groupings in India."
    )

    interests_text = (
        ", ".join(request.interests) if request.interests else "general sightseeing and local culture"
    )
    family_line = ""
    if request.trip_type == "family" and request.family_details is not None:
        family_line = (
            f"\nFamily breakdown: {request.family_details.adults} adult(s), "
            f"{request.family_details.children} child(ren), "
            f"{request.family_details.seniors} senior citizen(s)."
        )

    user_prompt = (
        f"Plan a trip in India with these details:\n"
        f"- Destination: {request.destination}\n"
        f"- Total group budget: INR {request.budget_inr:,}\n"
        f"- Trip length: {request.days} day(s)\n"
        f"- Travelers: {request.travelers}\n"
        f"- Trip type: {request.trip_type}{family_line}\n"
        f"- Interests: {interests_text}\n"
        f"- Pace: {request.pace}\n"
        "Keep the tone warm, clear, and easy to scan."
    )
    return system_prompt, user_prompt


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON even if a model wraps it in markdown fences or short preamble."""
    text = raw_text.strip() if isinstance(raw_text, str) else ""
    if not text:
        raise ModelProviderError(
            "The AI service returned an empty response. Please try again.",
            log_detail="empty_model_output",
        )

    # Strip ```json ... ``` fences if present.
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        # Fallback: extract outer {...} span.
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ModelProviderError(
                "The AI service returned an unreadable format. Please try again.",
                log_detail="non_json_model_output",
            )
        try:
            parsed = json.loads(text[start : end + 1])
        except (ValueError, RecursionError) as exc:
            raise ModelProviderError(
                "The AI service returned an unreadable format. Please try again.",
                log_detail="invalid_json_model_output",
            ) from exc

    if not isinstance(parsed, dict):
        raise ModelProviderError(
            "The AI service returned an unexpected response structure.",
            log_detail="json_root_not_object",
        )
    return parsed


def _clean_text(value: object, fallback: str, max_len: int) -> str:
    if not isinstance(value, str):
        return fallback
    cleaned = re.sub(r"\s+", " ", value).strip()
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def _clean_cost(value: object) -> int:
    """Accept one whole INR amount, including Indian and western digit grouping."""
    if isinstance(value, str):
        amount = re.fullmatch(
            r"(?:INR|₹)?\s*(\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.0+)?",
            value.strip(),
            flags=re.IGNORECASE,
        )
        if amount:
            return int(amount.group(1).replace(",", ""))
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise ValueError("Invalid daily cost")


def normalize_ai_payload(
    raw_text: str,
    request: ItineraryRequest,
    provider_label: str,
) -> ItineraryResponse:
    """Validate and normalize untrusted LLM text into our exact API schema."""
    payload = _extract_json_object(raw_text)
    raw_days = payload.get("days")
    if not isinstance(raw_days, list) or len(raw_days) != request.days:
        raise ModelProviderError(
            "The AI service returned an incomplete itinerary length. Please try again.",
            log_detail=(
                f"day_count_mismatch expected={request.days} "
                f"got={len(raw_days) if isinstance(raw_days, list) else 'non-list'}"
            ),
        )

    normalized_days: list[DayPlan] = []
    for idx, item in enumerate(raw_days, start=1):
        if not isinstance(item, dict):
            raise ModelProviderError(
                "The AI service returned an incomplete day plan. Please try again.",
                log_detail=f"day_item_not_dict index={idx}",
            )
        # Only mark a trip as AI-generated if the provider supplied the activities
        # and a real estimate for every day. Let the normal fallback policy handle
        # incomplete responses instead of silently inventing a plan.
        try:
            day = DayPlan(
                day=idx,
                title=_clean_text(item.get("title"), "", 120),
                morning=_clean_text(item.get("morning"), "", 800),
                afternoon=_clean_text(item.get("afternoon"), "", 800),
                evening=_clean_text(item.get("evening"), "", 800),
                estimated_cost_inr=_clean_cost(item.get("estimated_cost_inr")),
            )
        except (ValidationError, ValueError) as exc:
            raise ModelProviderError(
                "The AI service returned an incomplete day plan. Please try again.",
                log_detail=f"invalid_day_plan index={idx}",
            ) from exc
        normalized_days.append(day)

    estimated_total = sum(day.estimated_cost_inr for day in normalized_days)
    if estimated_total >= 2**53:  # Preserve integer precision in the browser.
        raise ModelProviderError(
            "The AI service returned an invalid cost estimate. Please try again.",
            log_detail="invalid_total_cost",
        )

    raw_notes = payload.get("planning_notes")
    notes: list[str] = []
    if isinstance(raw_notes, list):
        for note in raw_notes[:6]:
            if isinstance(note, str):
                cleaned_note = _clean_text(note, "", 280)
                if cleaned_note:
                    notes.append(cleaned_note)

    if not any("estimate" in note.lower() for note in notes):
        notes.append(ESTIMATE_DISCLAIMER)
    if not any("opening hours" in note.lower() or "verify" in note.lower() for note in notes):
        notes.append(LIVE_INFO_DISCLAIMER)

    summary = _clean_text(
        payload.get("summary"),
        (
            f"A {request.pace} {request.days}-day plan for {request.destination} "
            f"tailored for a {request.trip_type} trip."
        ),
        400,
    )

    return ItineraryResponse(
        destination=request.destination,
        summary=summary,
        days=normalized_days,
        estimated_total_inr=estimated_total,
        budget_inr=request.budget_inr,
        budget_status=compute_budget_status(estimated_total, request.budget_inr),
        travelers=request.travelers,
        trip_type=request.trip_type,
        pace=request.pace,
        interests=request.interests,
        generation_mode="ai",
        provider_label=provider_label,
        fallback_used=False,
        notice="AI-generated itinerary via a hosted language model API. Review details and confirm costs before booking.",
        planning_notes=notes,
    )


async def generate_with_openai(
    request: ItineraryRequest,
    settings: Settings,
) -> ItineraryResponse:
    """Call any OpenAI-compatible Chat Completions endpoint using httpx."""
    if not settings.openai_api_key:
        raise ModelProviderError(
            "No OpenAI-compatible API key is configured on the server.",
            log_detail="missing_openai_api_key",
        )

    system_prompt, user_prompt = build_prompt(request)
    endpoint = f"{settings.openai_base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "model": settings.openai_model,
        "temperature": 0.6,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.post(endpoint, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise ModelProviderError(
            "The AI service took too long to respond. Please try again in a moment.",
            log_detail="openai_timeout",
            reason="timeout",
        ) from exc
    except httpx.RequestError as exc:
        raise ModelProviderError(
            "Could not reach the AI service right now. Check your internet connection or try demo mode.",
            log_detail=f"openai_request_error type={type(exc).__name__}",
            reason="connection",
        ) from exc

    if response.status_code == 401 or response.status_code == 403:
        raise ModelProviderError(
            "The configured AI API key was rejected by the provider.",
            log_detail=f"openai_auth_error status={response.status_code}",
            reason="authentication",
        )
    if response.status_code == 429:
        raise _limit_error(response)
    if response.status_code >= 400:
        raise ModelProviderError(
            "The AI provider returned an error while generating your itinerary.",
            log_detail=f"openai_http_error status={response.status_code}",
        )

    try:
        data = response.json()
        raw_content = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError, RecursionError) as exc:
        raise ModelProviderError(
            "The AI service returned an unexpected response payload.",
            log_detail="openai_payload_shape_error",
        ) from exc

    return normalize_ai_payload(
        raw_content,
        request,
        provider_label=f"Hosted LLM ({settings.openai_model})",
    )


async def generate_with_gemini(
    request: ItineraryRequest,
    settings: Settings,
) -> ItineraryResponse:
    """Call Google's Gemini generateContent REST endpoint using httpx."""
    if not settings.gemini_api_key:
        raise ModelProviderError(
            "No Gemini API key is configured on the server.",
            log_detail="missing_gemini_api_key",
        )

    system_prompt, user_prompt = build_prompt(request)
    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    # Pass the key in a header (never in the URL query string) to avoid log leaks.
    headers = {
        "x-goog-api-key": settings.gemini_api_key,
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.6,
            "responseMimeType": "application/json",
        },
    }

    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.post(endpoint, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise ModelProviderError(
            "The AI service took too long to respond. Please try again in a moment.",
            log_detail="gemini_timeout",
            reason="timeout",
        ) from exc
    except httpx.RequestError as exc:
        raise ModelProviderError(
            "Could not reach the AI service right now. Check your internet connection or try demo mode.",
            log_detail=f"gemini_request_error type={type(exc).__name__}",
            reason="connection",
        ) from exc

    if response.status_code in {401, 403}:
        raise ModelProviderError(
            "The configured Gemini API key was rejected by the provider.",
            log_detail=f"gemini_auth_error status={response.status_code}",
            reason="authentication",
        )
    if response.status_code == 429:
        raise _limit_error(response)
    if response.status_code >= 400:
        raise ModelProviderError(
            "The AI provider returned an error while generating your itinerary.",
            log_detail=f"gemini_http_error status={response.status_code}",
        )

    try:
        data = response.json()
        parts = data["candidates"][0]["content"]["parts"]
        raw_content = "".join(
            part["text"] for part in parts
            if isinstance(part, dict) and not part.get("thought") and "text" in part
        )
    except (ValueError, KeyError, IndexError, TypeError, RecursionError) as exc:
        raise ModelProviderError(
            "The AI service returned an unexpected response payload.",
            log_detail="gemini_payload_shape_error",
        ) from exc

    return normalize_ai_payload(
        raw_content,
        request,
        provider_label=f"Hosted LLM ({settings.gemini_model})",
    )
