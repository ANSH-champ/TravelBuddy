"""Itinerary API routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from ..config import load_settings
from ..schemas import ItineraryRequest, ItineraryResponse
from ..services.itinerary_generator import generate_itinerary
from ..services.model_provider import ModelProviderError

router = APIRouter(prefix="/api/v1/itineraries", tags=["Itineraries"])


@router.post(
    "/generate",
    response_model=ItineraryResponse,
    summary="Generate a structured day-by-day India itinerary",
)
async def create_itinerary(payload: ItineraryRequest) -> ItineraryResponse:
    """Validate trip inputs and return a structured AI or rule-based demo itinerary."""
    settings = load_settings()
    try:
        return await generate_itinerary(payload, settings)
    except ModelProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=exc.user_message,
        ) from exc
