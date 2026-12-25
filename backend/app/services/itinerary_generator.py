"""Itinerary generation orchestration and rule-based demo planner.

This module makes the boundary between AI and non-AI logic unmistakable:
- `generate_itinerary()` calls a hosted LLM via `model_provider.py` only when
  configured credentials are available and enabled.
- `build_demo_itinerary()` is a deterministic, rule-based planner that works
  completely offline with zero API keys and is always labeled as demo mode.
"""

from __future__ import annotations

import logging
import re

from .model_provider import (
    ESTIMATE_DISCLAIMER,
    LIVE_INFO_DISCLAIMER,
    ModelProviderError,
    generate_with_gemini,
    generate_with_openai,
)
from ..config import Settings
from ..schemas import (
    DayPlan,
    FallbackReason,
    Interest,
    ItineraryRequest,
    ItineraryResponse,
    compute_budget_status,
)

logger = logging.getLogger("travelbuddy.generator")

# Curated highlights for popular Indian destinations. These are general travel
# suggestions — not live opening hours, availability, or verified pricing.
DESTINATION_GUIDES: dict[str, dict[str, object]] = {
    "jaipur": {
        "display_name": "Jaipur",
        "baseline_ppd": 3200,
        "days": [
            (
                "Pink City Classics",
                "Walk past the facade of Hawa Mahal and explore the City Palace courtyard area early before midday heat.",
                "Pause for a Rajasthani thali near the Walled City, then visit Jantar Mantar to see the historic astronomical instruments.",
                "Browse Bapu Bazaar or Johari Bazaar for textiles and handicrafts, followed by dinner at a rooftop café overlooking the old city.",
            ),
            (
                "Hill Forts & Panoramic Views",
                "Head up to Amber Fort for sculpted courtyards and hillside views; carry water and comfortable walking shoes.",
                "Stop for lunch near Jal Mahal lake promenade, then visit Jaigarh Fort or Nahargarh Fort for sweeping views over Jaipur.",
                "Enjoy a relaxed evening around MI Road or try traditional sweets and snacks at a well-known local eatery.",
            ),
            (
                "Art, Craft & Slow Lanes",
                "Visit Albert Hall Museum and stroll through Ram Niwas Garden in the cooler morning hours.",
                "Discover block-printing or blue-pottery workshops around Sanganer or local craft studios, with a casual café lunch.",
                "Spend sunset at Nahargarh's viewpoint ridge or unwind over a leisurely Rajasthani cultural dinner.",
            ),
            (
                "Stepwells & Quiet Corners",
                "Start early at Panna Meena ka Kund and the nearby hillside temples around Amber village.",
                "Explore Patrika Gate and Jawahar Circle for colorful architecture, followed by lunch in the C-Scheme neighborhood.",
                "Browse local souvenirs and wrap up the day with chai and street-side snacks.",
            ),
        ],
    },
    "goa": {
        "display_name": "Goa",
        "baseline_ppd": 3600,
        "days": [
            (
                "Coastal Ease & Fort Views",
                "Arrive and take a relaxed walk along Calangute, Candolim, or a quieter nearby stretch of North Goa sand.",
                "Try Goan fish curry rice or vegetarian xacuti at a shaded café, then rest during the warmest afternoon hours.",
                "Catch sunset around Chapora Fort or Aguada viewpoint and explore a relaxed seaside dinner spot.",
            ),
            (
                "Heritage & Riverside Charm",
                "Explore the colorful Latin Quarter of Fontainhas in Panaji on foot, noticing Indo-Portuguese balconies and cafés.",
                "Visit the churches of Old Goa including Basilica of Bom Jesus, then stop for lunch overlooking the Mandovi River.",
                "Take an easy riverside promenade stroll or check out a lively evening market depending on the season.",
            ),
            (
                "South Goa Calm & Beaches",
                "Head south toward Colva, Benaulim, or Palolem for softer waves and unhurried beach time.",
                "Have a leisurely coastal lunch and enjoy reading, swimming in lifeguard-marked zones, or café hopping.",
                "Watch the sky shift over the Arabian Sea with a laid-back dinner near the shoreline.",
            ),
            (
                "Markets & Spice Hills",
                "Take a morning drive inland to a spice plantation near Ponda to learn about cardamom, pepper, and cashew cultivation.",
                "Sample a homestyle Goan meal and browse small artisan shops around Mapusa or Panaji.",
                "Return toward the coast for a mellow sunset walk and local Goan desserts such as bebinca.",
            ),
        ],
    },
    "kerala": {
        "display_name": "Kerala",
        "baseline_ppd": 3400,
        "days": [
            (
                "Fort Kochi Heritage",
                "Stroll past the Chinese fishing nets, colonial lanes, and spice warehouses around Fort Kochi.",
                "Enjoy a traditional Kerala sadya or coastal lunch, then visit Mattancherry Palace and Jew Town antique shops.",
                "Watch sunset by the harbor promenade and consider attending a local Kathakali performance in the evening.",
            ),
            (
                "Tea Hills of Munnar",
                "Set out early along winding roads into the Munnar tea hills with scenic photo stops along the way.",
                "Visit a local tea museum or estate trail and savor warm Malabar snacks at a hillside café.",
                "Enjoy cool mountain air, a quiet stroll near town, and a hearty Kerala dinner.",
            ),
            (
                "Alleppey Backwaters",
                "Travel to Alappuzha (Alleppey) for a serene day cruise or shikara ride through palm-lined canals and lagoons.",
                "Share freshly prepared homestyle lunch while drifting past paddy fields and village embankments.",
                "Unwind near Alappuzha beach or your backwater stay as the water reflects dusk colors.",
            ),
            (
                "Wildlife & Western Ghats",
                "Explore misty viewpoints or a guided nature walk in the Western Ghats region (check seasonal access locally).",
                "Pause for spiced filter coffee and lunch, then visit a small cardamom or rubber estate.",
                "Wrap up with local souvenirs like banana chips and Kerala spices before heading back.",
            ),
        ],
    },
    "varanasi": {
        "display_name": "Varanasi",
        "baseline_ppd": 2500,
        "days": [
            (
                "River Ghats & Old Lanes",
                "Begin at dawn with a calm boat ride past Assi, Dashashwamedh, and Manikarnika ghats to see morning rituals.",
                "Walk carefully through the shaded old lanes toward Kashi Vishwanath area and sample simple local lunch and lassi.",
                "Return near Dashashwamedh Ghat before dusk to witness the evening Ganga Aarti from the steps or river.",
            ),
            (
                "Sarnath & Buddhist Heritage",
                "Take a morning trip to Sarnath to explore Dhamek Stupa, peaceful park grounds, and the archaeological museum.",
                "Have lunch back in the city and browse Banarasi silk weaving workshops to learn about traditional handloom craft.",
                "Enjoy a quiet sunset near Assi Ghat with kulhad chai and classical music if scheduled locally.",
            ),
            (
                "Temples, Culture & Street Flavors",
                "Visit Banaras Hindu University campus and the serene grounds of New Vishwanath Temple.",
                "Explore historic ghats on foot at a gentle pace and try iconic snacks like kachori-sabzi or tamatar chaat.",
                "Spend a quiet evening beside the river watching the lights come on along the ghats.",
            ),
        ],
    },
    "manali": {
        "display_name": "Manali",
        "baseline_ppd": 3300,
        "days": [
            (
                "Pine Forests & Old Manali",
                "Visit Hadimba Devi Temple nestled among towering deodar cedars in the crisp morning air.",
                "Cross into Old Manali for cozy hillside cafés serving Himachali dishes and trout or vegetarian bowls.",
                "Stroll along Mall Road for woollens, local honey, and evening views of the Kullu Valley.",
            ),
            (
                "Solang Valley & Alpine Views",
                "Leave early for Solang Valley to enjoy dramatic mountain scenery and optional seasonal outdoor activities.",
                "Have warm soup, momos, or siddu at a mountain dhaba while taking in the snowline views.",
                "Return to town by late afternoon to rest and enjoy dinner by the Beas River.",
            ),
            (
                "Naggar Castle & Villages",
                "Take a scenic drive to Naggar to explore the wooden heritage castle and the Roerich Art Gallery.",
                "Pause for lunch overlooking apple orchards and explore quiet village lanes around Vashisht.",
                "Unwind back in Manali with hot tea and a leisurely dinner.",
            ),
        ],
    },
    "udaipur": {
        "display_name": "Udaipur",
        "baseline_ppd": 3500,
        "days": [
            (
                "Lake Pichola & Royal Palaces",
                "Explore the expansive City Palace complex overlooking Lake Pichola before afternoon crowds build.",
                "Enjoy a lakeside Mewari meal, then visit Jagdish Temple and stroll the nearby heritage lanes.",
                "Take a calm sunset boat ride on Lake Pichola and admire the illuminated waterfront palaces.",
            ),
            (
                "Gardens, Lakes & Viewpoints",
                "Walk through the marble fountains and lotus pools of Saheliyon-ki-Bari in the morning.",
                "Relax with lunch near Fateh Sagar Lake and explore local miniature painting studios.",
                "Head up toward Monsoon Palace (Sajjangarh) or Ambrai Ghat area for dusk reflections over the water.",
            ),
            (
                "Crafts & Quiet Old City",
                "Visit Bagore Ki Haveli's historic courtyard and museum rooms during the morning hours.",
                "Shop for silver jewelry, leather diaries, and bandhani textiles around Hathi Pol Bazaar.",
                "Attend an evening folk dance showcase at the haveli if running, followed by a calm rooftop dinner.",
            ),
        ],
    },
    "rishikesh": {
        "display_name": "Rishikesh",
        "baseline_ppd": 2600,
        "days": [
            (
                "Ganga Ghats & Suspension Bridges",
                "Begin with a gentle riverside walk near Ram Jhula and explore nearby ashrams and cafés.",
                "Enjoy wholesome vegetarian thalis overlooking the emerald Ganga and browse small bookshops.",
                "Gather at Triveni Ghat or Parmarth Niketan for the serene evening Ganga Aarti.",
            ),
            (
                "Foothills, Trails & River Time",
                "Choose between an introductory guided river-rafting stretch (seasonal) or a peaceful yoga and meditation session.",
                "Recharge with fresh juices and mountain-view lunch, then visit the historic murals at the Beatles Ashram area.",
                "Spend sunset along a quiet sandy riverbank outside the busiest market lanes.",
            ),
            (
                "Neer Garh & Slow Mornings",
                "Hike gently toward Neer Garh Waterfall early in the morning with sturdy footwear and drinking water.",
                "Return for lunch in Tapovan and pick up herbal teas, incense, or handmade journals.",
                "End with an unhurried riverside café evening listening to the sound of the river.",
            ),
        ],
    },
    "delhi": {
        "display_name": "Delhi",
        "baseline_ppd": 3200,
        "days": [
            (
                "Old Delhi Heritage",
                "Start around Red Fort's exterior or interior grounds, then visit the grand courtyard of Jama Masjid.",
                "Navigate Chandni Chowk for classic chaat, parathas, or vegetarian North Indian favorites, followed by Raj Ghat.",
                "Enjoy an illuminated evening stroll around India Gate and Kartavya Path.",
            ),
            (
                "Mughal Gardens & South Delhi",
                "Walk the symmetrical gardens and sandstone arches of Humayun's Tomb in the morning.",
                "Have lunch in Khan Market or Lodi Colony, then explore the Qutub Minar complex and nearby Mehrauli ruins.",
                "Browse Dilli Haat for regional Indian crafts and taste dishes from different states in one open-air market.",
            ),
            (
                "Museums, Art & Calm Greens",
                "Explore the National Museum or crafts museum depending on your interests, followed by Lodhi Garden.",
                "Relax at a sunlit café in Hauz Khas Village or Sundar Nursery overlooking historic domes.",
                "Take in evening atmosphere at Connaught Place before wrapping up with dessert or kulfi.",
            ),
        ],
    },
    "mumbai": {
        "display_name": "Mumbai",
        "baseline_ppd": 4000,
        "days": [
            (
                "South Mumbai Classics",
                "Walk around the Gateway of India and historic Colaba lanes before the city gets busy.",
                "Explore the Chhatrapati Shivaji Maharaj Vastu Sangrahalaya museum and stop for an Irani café lunch.",
                "Catch sunset along Marine Drive's sea promenade and enjoy coastal snacks near Chowpatty.",
            ),
            (
                "Art Precincts & Bandra",
                "Visit Kala Ghoda art galleries, heritage architecture around Horniman Circle, and local bookshops.",
                "Head north to Bandra for street murals, leafy lanes, and vibrant café culture.",
                "Stroll along Bandstand or Carter Road at dusk and sample Mumbai classics like pav bhaji or vada pav.",
            ),
            (
                "Markets & Island Escape",
                "Consider a morning ferry to Elephanta Caves (weather and schedule permitting) to see rock-cut sculptures.",
                "Return for lunch near Fort and browse Crawford Market or Colaba Causeway for bargains and spices.",
                "Enjoy a relaxed evening dining experience overlooking the skyline or bay.",
            ),
        ],
    },
    "agra": {
        "display_name": "Agra",
        "baseline_ppd": 2700,
        "days": [
            (
                "Taj Mahal & Mughal Grandeur",
                "Visit the Taj Mahal around sunrise for softer light, cooler air, and calmer pathways.",
                "Enjoy Mughlai or vegetarian North Indian lunch, then explore the red sandstone courtyards of Agra Fort.",
                "Cross the Yamuna toward Mehtab Bagh for quiet sunset views of the marble monument across the river.",
            ),
            (
                "Fatehpur Sikri & Local Crafts",
                "Take a morning excursion to Fatehpur Sikri to admire the abandoned Mughal capital's courtyards and gateways.",
                "Return to Agra for lunch and see a traditional marble inlay (pietra dura) artisan demonstration.",
                "Pick up local petha sweets and spend a calm evening in Agra.",
            ),
        ],
    },
    "bengaluru": {
        "display_name": "Bengaluru",
        "baseline_ppd": 3300,
        "days": [
            (
                "Gardens & Filter Coffee",
                "Start with a crisp morning walk in Lalbagh Botanical Garden followed by classic masala dosa and filter coffee.",
                "Explore Tipu Sultan's Summer Palace and browse bookstores or lunch spots around MG Road and Church Street.",
                "Unwind in Indiranagar or Koramangala with dinner and relaxed café vibes.",
            ),
            (
                "Heritage Parks & Tech Culture",
                "Walk beneath the rain trees of Cubbon Park and admire the architecture of Vidhana Soudha from outside.",
                "Visit Bangalore Palace or the Visvesvaraya Industrial & Technological Museum, with South Indian lunch nearby.",
                "Explore local craft markets or enjoy a slow rooftop evening.",
            ),
        ],
    },
    "leh": {
        "display_name": "Leh",
        "baseline_ppd": 4200,
        "days": [
            (
                "Gentle Acclimatization",
                "Keep Day 1 very light to adjust to high altitude — hydrate well and rest after arrival.",
                "Take a slow afternoon walk around Leh Market with light warm meals like thukpa or momos.",
                "Enjoy sunset views from Shanti Stupa if you feel well-rested; avoid strenuous climbs on Day 1.",
            ),
            (
                "Monasteries of the Indus Valley",
                "Visit Thiksey and Shey monasteries at a steady pace for sweeping valley views and Buddhist art.",
                "Stop for a peaceful lunch near Leh and explore Leh Palace's historic corridors.",
                "Stroll quietly around town and pack warm layers for crisp evening temperatures.",
            ),
            (
                "Scenic Valley Day Trip",
                "Plan a high-altitude day excursion (such as Pangong Lake or Nubra route) only after acclimatizing and confirming permits and road conditions locally.",
                "Pause for tea and hot lunch at mountain stops along the route.",
                "Return carefully before dark and keep the evening restful.",
            ),
        ],
    },
}

DESTINATION_ALIASES: dict[str, str] = {
    "pink city": "jaipur",
    "kochi": "kerala",
    "cochin": "kerala",
    "munnar": "kerala",
    "alleppey": "kerala",
    "alappuzha": "kerala",
    "banaras": "varanasi",
    "benaras": "varanasi",
    "kashi": "varanasi",
    "bombay": "mumbai",
    "new delhi": "delhi",
    "ncr": "delhi",
    "bangalore": "bengaluru",
    "ladakh": "leh",
    "leh ladakh": "leh",
    "leh-ladakh": "leh",
    "north goa": "goa",
    "south goa": "goa",
    "panaji": "goa",
    "city of lakes": "udaipur",
}

INTEREST_ADDONS: dict[Interest, str] = {
    "food": "Save room for a signature regional dish or a well-rated local food street.",
    "history": "Look for heritage stories, museum plaques, or a local walking guide for extra context.",
    "nature": "Build in a shaded park, viewpoint, or lakeside pause to slow down in nature.",
    "adventure": "Ask locally about licensed outdoor options (cycling, treks, or water sports) suitable for your group.",
    "spirituality": "Keep a quiet moment at a temple, shrine, or calm waterfront space.",
    "shopping": "Set aside time for local handicrafts, textiles, or spices from family-run stalls.",
}

PACE_MULTIPLIERS = {
    "relaxed": 0.92,
    "balanced": 1.0,
    "packed": 1.15,
}

PACE_NOTES = {
    "relaxed": "Kept a relaxed pace with fewer back-to-back stops and longer midday breaks.",
    "balanced": "Balanced sightseeing with unhurried meals and flexible afternoon breathing room.",
    "packed": "Planned a fuller schedule — start early each morning and leave buffer for traffic.",
}

TRIP_TYPE_NOTES = {
    "solo": "Solo travel note: choose centrally located stays, share your daily plan with someone trusted, and confirm late-evening transit options.",
    "partner": "Partner trip note: leave one open evening slot for a spontaneous sunset viewpoint or quiet dinner together.",
    "family": "Family trip note: group nearby stops together to minimize commute fatigue and keep extra hydration and snack breaks handy.",
    "friends": "Friends trip note: agree on a shared daily kitty or split-expense tracker so group meals and cabs stay effortless.",
}

# One template per supported day. Keep arrival first and farewell last.
GENERIC_DAY_TEMPLATES = [
    (
        "Arrival & Neighborhood Walk",
        "Start with a relaxed orientation walk through the central area of {dest} and visit its most recognized landmark.",
        "Enjoy a welcoming local lunch featuring regional specialties of {dest}, followed by a nearby museum or cultural stop.",
        "Watch dusk settle at a popular promenade, square, or rooftop café in {dest}.",
    ),
    (
        "Heritage & Local Craft",
        "Dedicate the morning to historic monuments, older quarters, or architecture around {dest}.",
        "Pause for a leisurely meal and explore a traditional market, craft workshop, or neighborhood bazaar in {dest}.",
        "Take in local music, a cultural evening show if available, or a relaxed dinner trying a new dish.",
    ),
    (
        "Scenic Corners & Nature",
        "Head out early toward the greenest park, hill viewpoint, riverfront, or peaceful outskirts of {dest}.",
        "Have a calm lunch near the scenic area and enjoy an unhurried afternoon coffee or picnic break.",
        "Return to town for sunset views and light street-side snacks.",
    ),
    (
        "Hidden Gems & Slow Lanes",
        "Wander quieter lanes and lesser-known temples, galleries, or heritage spots in {dest}.",
        "Revisit your favorite café or sample a second regional meal style during lunch.",
        "Explore an evening hangout popular with residents for a grounded feel of {dest}.",
    ),
    (
        "Day Excursion & Surrounding Region",
        "Plan a half-day or full-day trip to a well-known town, viewpoint, or nature spot just outside {dest}.",
        "Have a simple local dhaba or family-run restaurant lunch along the route.",
        "Head back before dark and keep dinner casual and comforting.",
    ),
    (
        "A Taste of the Region",
        "Look for a busy breakfast counter in {dest} and try a dish you haven't ordered yet.",
        "Learn how a local specialty is made at a cooking class or a small family restaurant.",
        "Compare sweet and savory snacks on a short walk near your stay.",
    ),
    (
        "Architecture in Focus",
        "Follow a walking route linking two public buildings in {dest} with contrasting architectural styles.",
        "Break for lunch and look for a local history exhibit or photo archive nearby.",
        "Return to a favorite facade for evening light and sketch or photograph its details.",
    ),
    (
        "A Day with Local Makers",
        "Ask about a hands-on craft demonstration or studio visit in {dest}.",
        "Try making a small piece at a workshop, or learn about the materials at a craft cooperative.",
        "Visit an independent shop and meet the makers behind locally produced goods.",
    ),
    (
        "Beyond the Center",
        "Choose a residential neighborhood of {dest} away from the main sights and take local transit there.",
        "Try the neighborhood lunch spot, then walk through a public garden or community square.",
        "Take the scenic route back to your stay and try a different dinner spot along the way.",
    ),
    (
        "An Unhurried Day Outdoors",
        "Choose an easy nature trail or a shaded walking path near {dest} for a morning outdoors.",
        "Pack a picnic or stop for a simple lunch, then spend the afternoon reading or birdwatching.",
        "Take a short walk in the cooler air before a quiet meal near your accommodation.",
    ),
    (
        "Stories and Performance",
        "Explore a local bookshop, library or cultural center to learn about writers and artists from {dest}.",
        "Check the day's listings for theater, dance or music, and leave time for a leisurely lunch.",
        "Attend a performance if available, or watch a regional film at a local cinema.",
    ),
    (
        "A Local Market Day",
        "Visit the fresh produce market in {dest} while vendors are setting up for the day.",
        "Ask about seasonal ingredients and try a lunch that features one of them.",
        "Pick up local tea and snacks for a relaxed evening back at your stay.",
    ),
    (
        "Room for Discovery",
        "Use a recommendation from your host to visit a part of {dest} you haven't seen yet.",
        "Leave room for an activity postponed earlier in the trip and eat nearby.",
        "Revisit your favorite neighborhood for dinner and collect photos from the journey.",
    ),
    (
        "Flavors, Markets & Farewell",
        "Spend a calm final morning capturing photos at a favorite spot you missed earlier in {dest}.",
        "Pick up regional edible treats, textiles, or handmade keepsakes before a memorable farewell lunch.",
        "Keep the evening relaxed for packing, sunset tea, and smooth onward travel.",
    ),
]


def _lookup_guide(destination: str) -> dict[str, object] | None:
    normalized = re.sub(r"\s+", " ", destination.casefold()).strip()
    if normalized in DESTINATION_GUIDES:
        return DESTINATION_GUIDES[normalized]
    if normalized in DESTINATION_ALIASES:
        return DESTINATION_GUIDES[DESTINATION_ALIASES[normalized]]
    # Match "Jaipur, Rajasthan" without treating "Uttarkashi" as "Kashi".
    for key in DESTINATION_GUIDES:
        if re.search(rf"\b{re.escape(key)}\b", normalized):
            return DESTINATION_GUIDES[key]
    for alias, target in DESTINATION_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            return DESTINATION_GUIDES[target]
    return None


def _scale_group_daily_cost(
    baseline_ppd: int,
    travelers: int,
    pace: str,
    user_budget_inr: int,
    days: int,
) -> tuple[int, bool]:
    """Estimate realistic group daily spend while respecting shared-stay savings."""
    # Rough room-sharing factor so 2 travelers don't pay literally 2x hotel cost.
    effective_heads = 1.0 + (travelers - 1) * 0.72
    pace_factor = PACE_MULTIPLIERS.get(pace, 1.0)
    raw_daily = baseline_ppd * effective_heads * pace_factor
    raw_total = raw_daily * days

    # If the user entered a lower budget, adapt the plan estimate downward modestly
    # (floor at 60% of baseline) so demo output responds to budget without faking unrealistic totals.
    if user_budget_inr < raw_total:
        adapted_daily = max(raw_daily * 0.6, user_budget_inr / days)
        return round(adapted_daily / 50) * 50, True
    if user_budget_inr > raw_total * 1.4:
        # Slightly elevate comfort tier within reason.
        adapted_daily = min(raw_daily * 1.25, user_budget_inr / days)
        return round(adapted_daily / 50) * 50, False
    return round(raw_daily / 50) * 50, False


def _allocate_day_costs(base_daily_cost: int, days: int) -> list[int]:
    """Give subtle, realistic day-to-day variation (lighter arrival/departure)."""
    if days == 1:
        return [max(100, base_daily_cost)]
    costs: list[int] = []
    for day_num in range(1, days + 1):
        if day_num == 1:
            weight = 0.9
        elif day_num == days:
            weight = 0.85
        elif day_num % 2 == 0:
            weight = 1.12
        else:
            weight = 1.03
        cost = max(100, round((base_daily_cost * weight) / 50) * 50)
        costs.append(cost)
    return costs


def build_demo_itinerary(
    request: ItineraryRequest,
    *,
    fallback_reason: FallbackReason | None = None,
    notice: str | None = None,
) -> ItineraryResponse:
    """Create a tailored, rule-based India itinerary without calling an AI model."""
    guide = _lookup_guide(request.destination)
    display_dest = request.destination
    baseline_ppd = int(guide["baseline_ppd"]) if guide else 2900
    curated_days: list[tuple[str, str, str, str]] = (
        list(guide["days"]) if guide else []  # type: ignore[arg-type]
    )
    # A curated opening already introduces the destination.
    extra_days = GENERIC_DAY_TEMPLATES[1:] if curated_days else GENERIC_DAY_TEMPLATES

    daily_estimate, budget_tight = _scale_group_daily_cost(
        baseline_ppd=baseline_ppd,
        travelers=request.travelers,
        pace=request.pace,
        user_budget_inr=request.budget_inr,
        days=request.days,
    )
    day_costs = _allocate_day_costs(daily_estimate, request.days)

    day_plans: list[DayPlan] = []
    for idx in range(request.days):
        day_num = idx + 1
        if idx < len(curated_days):
            title, morning, afternoon, evening = curated_days[idx]
        else:
            template_idx = -1 if day_num == request.days and day_num > 1 else idx - len(curated_days)
            title, raw_m, raw_a, raw_e = extra_days[template_idx]
            morning = raw_m.format(dest=display_dest)
            afternoon = raw_a.format(dest=display_dest)
            evening = raw_e.format(dest=display_dest)

        # Weave selected interests into the itinerary cleanly, one nudge per day.
        if request.interests:
            interest = request.interests[idx % len(request.interests)]
            evening = f"{evening} {INTEREST_ADDONS[interest]}"

        if request.pace == "packed":
            morning = f"Start early (~7:30–8:00 AM): {morning[0].lower()}{morning[1:]}"
        elif request.pace == "relaxed":
            morning = f"Ease into the day: {morning[0].lower()}{morning[1:]}"

        if request.trip_type == "family" and request.family_details is not None:
            if request.family_details.seniors > 0 and day_num == 1:
                afternoon = f"{afternoon} Keep transit short with shaded seating breaks for senior travelers."
            if request.family_details.children > 0 and day_num == min(2, request.days):
                afternoon = f"{afternoon} Add a fun snack or short outdoor break tailored for children."

        day_plans.append(
            DayPlan(
                day=day_num,
                title=title,
                morning=morning,
                afternoon=afternoon,
                evening=evening,
                estimated_cost_inr=day_costs[idx],
            )
        )

    estimated_total = sum(day.estimated_cost_inr for day in day_plans)
    budget_status = compute_budget_status(estimated_total, request.budget_inr)

    interests_phrase = (
        f" focusing on {', '.join(request.interests)}"
        if request.interests
        else " blending culture, food, and sightseeing"
    )
    group_phrase = (
        f"{request.travelers} travelers ({request.trip_type})"
        if request.travelers > 1
        else "a solo traveler"
    )
    summary = (
        f"A {request.pace} {request.days}-day demo plan for {display_dest} designed for "
        f"{group_phrase}{interests_phrase}."
    )

    planning_notes: list[str] = [
        PACE_NOTES[request.pace],
        TRIP_TYPE_NOTES[request.trip_type],
    ]
    if request.trip_type == "family" and request.family_details is not None:
        fd = request.family_details
        planning_notes.append(
            f"Family composition noted: {fd.adults} adult(s), {fd.children} child(ren), and {fd.seniors} senior(s)."
        )
    if budget_tight or budget_status != "within_budget":
        planning_notes.append(
            f"Budget check: your ₹{request.budget_inr:,} budget is tight for {request.travelers} traveler(s) over {request.days} day(s); consider budget stays, public transit, or shortening one excursion."
        )
    else:
        planning_notes.append(
            f"Budget check: rough estimates sit comfortably within your ₹{request.budget_inr:,} target (excluding major intercity flights/trains unless you reserve part of the budget for them)."
        )
    if not guide:
        planning_notes.append(
            f"This is a general plan for {display_dest}. Check local travel times and choose specific stops before you go."
        )
    planning_notes.append(ESTIMATE_DISCLAIMER)
    planning_notes.append(LIVE_INFO_DISCLAIMER)

    default_notice = (
        notice
        or "This demo pairs prewritten travel suggestions with your trip preferences."
    )

    return ItineraryResponse(
        destination=display_dest,
        summary=summary,
        days=day_plans,
        estimated_total_inr=estimated_total,
        budget_inr=request.budget_inr,
        budget_status=budget_status,
        travelers=request.travelers,
        trip_type=request.trip_type,
        pace=request.pace,
        interests=request.interests,
        generation_mode="demo",
        provider_label="TravelBuddy demo planner (rule-based)",
        fallback_used=fallback_reason is not None,
        fallback_reason=fallback_reason,
        notice=default_notice,
        planning_notes=planning_notes,
    )


async def generate_itinerary(
    request: ItineraryRequest,
    settings: Settings,
) -> ItineraryResponse:
    """Route generation to the configured AI provider or the honest demo planner."""
    if settings.provider_missing_explicit_key():
        if settings.allow_demo_fallback:
            return build_demo_itinerary(
                request,
                fallback_reason="missing_key",
                notice="AI planning is unavailable because the provider isn’t configured. This plan uses the demo planner.",
            )
        raise ModelProviderError(
            f"AI provider '{settings.ai_provider}' is selected, but no API key is configured on the server.",
            log_detail=f"explicit_provider_missing_key provider={settings.ai_provider}",
        )

    provider = settings.resolve_provider()
    if provider == "demo":
        return build_demo_itinerary(request)

    try:
        if provider == "openai":
            return await generate_with_openai(request, settings)
        return await generate_with_gemini(request, settings)
    except ModelProviderError as exc:
        logger.warning(
            "AI provider failed (provider=%s, detail=%s)", provider, exc.log_detail
        )
        if settings.allow_demo_fallback:
            return build_demo_itinerary(
                request,
                fallback_reason=exc.reason,
                notice=f"AI planning is unavailable. {exc.user_message} Showing a rule-based demo itinerary.",
            )
        raise
