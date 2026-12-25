"""Optional loopback browser fixture. No external provider or credentials are used.

Run from the project root with python -m backend.tests.preview_provider.
A one-day Kochi trip gets a synthetic model reply. Other trips reproduce the
credit error seen on the live service. This fixture is never loaded by the app.
"""

import os

import uvicorn
from fastapi.responses import JSONResponse

from .test_provider_output import DAY, plan


def create_preview():
    os.environ.update(
        AI_PROVIDER="openai", OPENAI_MODEL="browser-test-fixture",
        OPENAI_API_KEY="test-only", GEMINI_API_KEY="",
        OPENAI_BASE_URL="http://127.0.0.1:8011/fixture",
        ALLOW_DEMO_FALLBACK="true", NO_PROXY="127.0.0.1,localhost",
    )
    from backend.app.main import create_app

    app = create_app()

    @app.post("/fixture/chat/completions")
    async def synthetic_provider(body: dict):
        prompt = body["messages"][-1]["content"]
        if "Destination: Kochi\n" in prompt and "Trip length: 1 day" in prompt:
            return {"choices": [{"message": {"content": plan(DAY)}}]}
        return JSONResponse(
            {"error": {"code": "credit_balance_exhausted", "type": "insufficient_quota"}},
            status_code=429,
        )

    return app


if __name__ == "__main__":
    uvicorn.run(create_preview(), host="127.0.0.1", port=8011)
