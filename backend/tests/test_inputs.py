"""Offline checks for trip validation, budget labels, and demo plan coverage."""

import pytest
from pydantic import ValidationError

from backend.app.schemas import (
    MAX_BUDGET_INR,
    MAX_DAYS,
    MAX_TRAVELERS,
    ItineraryRequest,
    compute_budget_status,
)
from backend.app.services.itinerary_generator import (
    DESTINATION_GUIDES,
    build_demo_itinerary,
)


def trip(**changes: object) -> ItineraryRequest:
    values = dict(destination="Jaipur", budget_inr=15000, travelers=1, days=3, trip_type="solo")
    return ItineraryRequest.model_validate(values | changes)


@pytest.mark.parametrize(
    "value", [True, 0.1, 1200.5, "4000.1", "2,,00", "12,3", 10**399, MAX_BUDGET_INR + 1]
)
def test_invalid_budgets_are_rejected_without_rounding(value: object) -> None:
    with pytest.raises(ValidationError) as error:
        trip(budget_inr=value)
    assert error.value.errors()[0]["loc"] == ("budget_inr",)


@pytest.mark.parametrize(
    "value, expected",
    [(1, 1), ("1,50,000", 150000), ("150,000.00", 150000), ("10,00,00,000", MAX_BUDGET_INR)],
)
def test_whole_rupee_budgets(value: object, expected: int) -> None:
    assert trip(budget_inr=value).budget_inr == expected


@pytest.mark.parametrize("member", ["adults", "children", "seniors"])
def test_boolean_is_not_a_family_member_count(member: str) -> None:
    with pytest.raises(ValidationError) as error:
        trip(trip_type="family", family_details={member: True})
    assert error.value.errors()[0]["loc"] == ("family_details", member)


def test_budget_status_includes_exactly_fifteen_percent_over() -> None:
    assert compute_budget_status(3000, 3000) == "within_budget"
    assert compute_budget_status(3001, 3000) == "near_budget"
    assert compute_budget_status(3450, 3000) == "near_budget"
    assert compute_budget_status(3451, 3000) == "over_budget"


@pytest.mark.parametrize("place", ["Uttarkashi", "Goaltore", "Agraharam", "जयपुर"])
def test_partial_names_do_not_match_unrelated_guides(place: str) -> None:
    result = build_demo_itinerary(trip(destination=place))
    assert result.destination == place
    assert place in result.days[0].morning


@pytest.mark.parametrize("place, guide", [("Jaipur, Rajasthan", "jaipur"), ("  New  Delhi ", "delhi"), ("Banaras (UP)", "varanasi")])
def test_city_names_still_match_with_region_and_alias(place: str, guide: str) -> None:
    result = build_demo_itinerary(trip(destination=place))
    assert result.days[0].title == DESTINATION_GUIDES[guide]["days"][0][0]


@pytest.mark.parametrize("destination", [*DESTINATION_GUIDES, "Pondicherry"])
def test_all_demo_lengths_have_distinct_days_and_correct_totals(destination: str) -> None:
    for day_count in range(1, MAX_DAYS + 1):
        request = trip(
            destination=destination,
            days=day_count,
            trip_type="family",
            travelers=MAX_TRAVELERS,
            family_details={"adults": MAX_TRAVELERS - 2, "children": 1, "seniors": 1},
            pace="relaxed",
            interests=["food", "nature", "food"],
        )
        result = build_demo_itinerary(request)
        assert result.generation_mode == "demo"
        assert result.interests == ["food", "nature"]
        assert [day.day for day in result.days] == list(range(1, day_count + 1))
        assert len({day.morning for day in result.days}) == day_count
        assert all("Farewell" not in day.title for day in result.days[:-1])
        assert all("Arrival" not in day.title for day in result.days[1:])
        assert result.estimated_total_inr == sum(day.estimated_cost_inr for day in result.days)
