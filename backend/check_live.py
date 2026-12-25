"""Run explicitly against the local app. A configured provider may bill one request."""

import argparse
import sys

import httpx


def check(port: int, expected: str) -> int:
    trip = {
        "destination": "Jaipur",
        "budget_inr": 15000,
        "days": 2,
        "travelers": 2,
        "trip_type": "partner",
        "interests": ["food", "history"],
        "pace": "balanced",
    }
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=105, trust_env=False) as client:
        health = client.get("/api/health")
        health.raise_for_status()
        config = health.json()
        print("Configured provider:", config["configured_provider"])
        print("Demo fallback enabled:", config["fallback_enabled"])
        if expected == "demo" and config["active_mode"] != "demo":
            print("Refusing to run a demo check against a configured AI provider.")
            return 1
        response = client.post("/api/v1/itineraries/generate", json=trip)
        print("Itinerary HTTP status:", response.status_code)
        if response.is_error:
            print("Itinerary request failed. Check the local server logs.")
            return 1
        plan = response.json()

    mode = plan["generation_mode"]
    print("Actual source:", mode, "-", plan["provider_label"])
    print("Fallback used:", plan["fallback_used"], "| Reason:", plan.get("fallback_reason"))
    days = plan["days"]
    checks = {
        "destination and group": all(plan[key] == trip[key] for key in ("destination", "travelers", "trip_type", "budget_inr", "pace", "interests")),
        "day sequence": [d["day"] for d in days] == list(range(1, trip["days"] + 1)),
        "daily activities": all(d[k].strip() for d in days for k in ("title", "morning", "afternoon", "evening")),
        "cost total": sum(d["estimated_cost_inr"] for d in days) == plan["estimated_total_inr"],
        "expected source": mode == expected and plan["fallback_used"] is False and not plan.get("fallback_reason"),
    }
    for label, passed in checks.items():
        print("PASS" if passed else "FAIL", label)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--expect", choices=("ai", "demo"), default="ai")
    args = parser.parse_args()
    try:
        sys.exit(check(args.port, args.expect))
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as exc:
        sys.exit(f"Live check failed ({type(exc).__name__}). Check the local server and response format.")
