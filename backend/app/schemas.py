"""Pydantic request and response models for TravelBuddy.

Using typed schemas gives us two wins automatically:
1. Invalid requests are rejected on the server before reaching AI or demo logic.
2. FastAPI publishes accurate, interactive docs at `/docs`.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TripType = Literal["solo", "partner", "family", "friends"]
Interest = Literal[
    "food",
    "history",
    "nature",
    "adventure",
    "spirituality",
    "shopping",
]
Pace = Literal["relaxed", "balanced", "packed"]
BudgetStatus = Literal["within_budget", "near_budget", "over_budget"]
GenerationMode = Literal["ai", "demo"]
FallbackReason = Literal[
    "missing_key", "authentication", "insufficient_quota", "credit_balance_exhausted",
    "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded", "organization_usage_limit_exceeded",
    "rate_limited", "quota_or_rate_limit", "timeout", "connection", "provider_error",
]

MAX_DAYS = 14
MAX_TRAVELERS = 20
MAX_BUDGET_INR = 100_000_000

# Accept plain amounts and correctly grouped Indian or Western currency strings.
_WHOLE_RUPEES = re.compile(
    r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})(?:\.0+)?"
)


class FamilyDetails(BaseModel):
    """Optional breakdown of travelers when trip_type is 'family'."""

    model_config = ConfigDict(extra="forbid")

    adults: int = Field(0, ge=0, le=MAX_TRAVELERS, description="Number of adults")
    children: int = Field(0, ge=0, le=MAX_TRAVELERS, description="Number of children")
    seniors: int = Field(
        0, ge=0, le=MAX_TRAVELERS, description="Number of senior citizens"
    )

    @field_validator("adults", "children", "seniors", mode="before")
    @classmethod
    def reject_boolean_counts(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Family member counts must be whole numbers.")
        return value

    @property
    def total(self) -> int:
        return self.adults + self.children + self.seniors


class ItineraryRequest(BaseModel):
    """Validated input accepted by POST /api/v1/itineraries/generate."""

    model_config = ConfigDict(extra="ignore")

    destination: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="City, region, or state in India (e.g., Jaipur, Kerala, Goa).",
        examples=["Jaipur"],
    )
    budget_inr: int = Field(
        ...,
        gt=0,
        le=MAX_BUDGET_INR,
        description="Total trip budget in whole Indian rupees (must be positive).",
        examples=[15000],
    )
    days: int = Field(
        ...,
        ge=1,
        le=MAX_DAYS,
        description=f"Trip length in days (1 to {MAX_DAYS}).",
        examples=[3],
    )
    travelers: int = Field(
        ...,
        ge=1,
        le=MAX_TRAVELERS,
        description=f"Total number of travelers (1 to {MAX_TRAVELERS}).",
        examples=[2],
    )
    trip_type: TripType = Field(
        ...,
        description="Who is travelling together.",
        examples=["friends"],
    )
    interests: list[Interest] = Field(
        default_factory=list,
        description="Optional interests to emphasize in the itinerary.",
        examples=[["food", "history"]],
    )
    pace: Pace = Field(
        default="balanced",
        description="Preferred daily pace.",
        examples=["balanced"],
    )
    family_details: FamilyDetails | None = Field(
        default=None,
        description="Optional adults/children/seniors breakdown for family trips.",
    )

    @field_validator("destination", mode="before")
    @classmethod
    def clean_destination(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Destination must be text.")
        # Collapse extra whitespace and drop control characters.
        cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            raise ValueError("Please enter a destination.")
        if len(cleaned) < 2:
            raise ValueError("Destination must be at least 2 characters long.")
        if not any(ch.isalpha() for ch in cleaned):
            raise ValueError("Destination must include letters (for example, Jaipur).")
        return cleaned

    @field_validator("budget_inr", mode="before")
    @classmethod
    def normalize_budget(cls, value: object) -> int:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("Please enter your trip budget in rupees.")
            if not _WHOLE_RUPEES.fullmatch(value):
                raise ValueError("Enter a budget in whole rupees, for example 15,000.")
            value = int(value.partition(".")[0].replace(",", ""))
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Budget must be a whole number in rupees.")
        if value <= 0:
            raise ValueError("Budget must be greater than ₹0.")
        if value > MAX_BUDGET_INR:
            raise ValueError("Budget cannot exceed ₹10,00,00,000.")
        return value

    @field_validator("days", "travelers", mode="before")
    @classmethod
    def reject_booleans_and_decimals(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Value must be a whole number.")
        if isinstance(value, float) and not value.is_integer():
            raise ValueError("Value must be a whole number.")
        return value

    @field_validator("interests", mode="after")
    @classmethod
    def deduplicate_interests(cls, value: list[Interest]) -> list[Interest]:
        seen: set[Interest] = set()
        result: list[Interest] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result

    @model_validator(mode="after")
    def validate_trip_type_counts(self) -> "ItineraryRequest":
        if self.trip_type == "solo" and self.travelers != 1:
            raise ValueError("Solo trips must have exactly 1 traveler.")
        if self.trip_type == "partner" and self.travelers != 2:
            raise ValueError("Partner trips must have exactly 2 travelers.")
        if self.trip_type == "family":
            if self.family_details is not None:
                family_total = self.family_details.total
                if family_total < 1:
                    raise ValueError(
                        "A family trip must include at least 1 adult, child, or senior."
                    )
                if family_total != self.travelers:
                    raise ValueError(
                        "Total travelers must match the sum of adults, children, and seniors."
                    )
        else:
            self.family_details = None
        return self


class DayPlan(BaseModel):
    """Structured plan for a single day of the trip."""

    day: int = Field(..., ge=1, le=MAX_DAYS)
    title: str = Field(..., min_length=2, max_length=120)
    morning: str = Field(..., min_length=5, max_length=800)
    afternoon: str = Field(..., min_length=5, max_length=800)
    evening: str = Field(..., min_length=5, max_length=800)
    estimated_cost_inr: int = Field(..., ge=0)


class ItineraryResponse(BaseModel):
    """Structured itinerary returned to the TravelBuddy frontend."""

    destination: str
    summary: str
    days: list[DayPlan]
    estimated_total_inr: int = Field(..., ge=0)
    budget_inr: int = Field(..., gt=0)
    budget_status: BudgetStatus
    travelers: int = Field(..., ge=1, le=MAX_TRAVELERS)
    trip_type: TripType
    pace: Pace
    interests: list[Interest]
    generation_mode: GenerationMode
    provider_label: str
    fallback_used: bool = False
    fallback_reason: FallbackReason | None = None
    notice: str | None = None
    planning_notes: list[str]


class HealthResponse(BaseModel):
    """Non-sensitive service status returned by GET /api/health."""

    status: Literal["ok"]
    service: str
    active_mode: GenerationMode = Field(
        description="Configured mode only. Check generation_mode on each itinerary for its actual source."
    )
    configured_provider: Literal["openai", "gemini", "none"]
    fallback_enabled: bool


def compute_budget_status(estimated_total: int, budget_inr: int) -> BudgetStatus:
    """Classify estimated spend against the user's stated budget."""
    if estimated_total <= budget_inr:
        return "within_budget"
    # Integer comparison includes the exact 15% boundary without float rounding.
    if estimated_total * 100 <= budget_inr * 115:
        return "near_budget"
    return "over_budget"
