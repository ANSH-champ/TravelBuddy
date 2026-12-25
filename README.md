# TravelBuddy — India AI Trip Planner

TravelBuddy is a responsive web app that helps travelers plan day-by-day trips across India. Users enter their destination, budget in Indian rupees (`₹`), trip length (1–14 days), group type/size, interests, and preferred pace, and receive a structured itinerary with rough cost estimates and planning notes.

Built as a clean, understandable first release for a second-year CSE student exploring web APIs and AI integration.

## Exploring the planner

Browse the four cover landscapes using the arrows, indicator bars or a horizontal swipe. Select the location name or a destination card to start with that place. **Surprise me** chooses from the twelve curated destinations.

Enter a destination, duration and total group budget in the trip bar. **Plan my trip** opens the traveler, interest and pace options. **Generate itinerary** sends the details to the planner. You can edit a plan or use the print dialog to save it as a PDF. Editing a trip cancels its pending request and clears results that no longer match.

The cover, buttons and cursor respond to motion preferences. The ring follows a mouse only. Keyboard users can move through destination suggestions with the arrow keys and use Enter to choose or Escape to dismiss. The typefaces and images are served locally.

---

## Architecture Overview

TravelBuddy uses a single-origin local setup: **FastAPI** serves both the JSON API and the existing vanilla **HTML/CSS/JS** frontend.

```text
Browser (index.html + css/ + js/)
        │
        │  POST /api/v1/itineraries/generate
        ▼
FastAPI Backend (backend/app/main.py)
        ├── schemas.py             → Pydantic validation (request & response)
        ├── routes/itineraries.py  → HTTP endpoint & safe error mapping
        └── services/
              ├── itinerary_generator.py → Orchestrates AI vs. Demo mode + rule-based planner
              └── model_provider.py      → Vendor-isolated hosted LLM client (OpenAI-compatible / Gemini)
```

### What is truly AI vs. rule-based demo logic?

TravelBuddy calls an existing model through a provider API. It also has an offline planner. Check the source badge on each itinerary.

- **AI itinerary** means the configured provider returned a usable plan. The backend validates the days and costs, computes the total and returns `generation_mode: "ai"` with `fallback_used: false`.
- **Demo fallback** means AI planning failed. The app explains why a rule-based plan was used. The API returns `generation_mode: "demo"`, `fallback_used: true` and a safe `fallback_reason` such as `credit_balance_exhausted`.
- **Demo itinerary** means the offline planner was selected directly, either by `AI_PROVIDER=demo` or by automatic selection with no keys. It returns `generation_mode: "demo"` and `fallback_used: false`. Both demo paths use curated suggestions for twelve destinations and a general template for other cities.

All costs are **rough estimates** in INR — TravelBuddy does not query live hotel fares, ticket prices, opening hours, or real-time weather/travel conditions.

---

## Project Structure

```text
TravelBuddy/
├── index.html                        # Primary frontend page
├── css/style.css                     # Type, form controls, preview, itinerary and print styles
├── css/journeys.css                  # Cover, responsive navigation, trip bar, gallery and motion
├── js/script.js                      # Validation, live preview, fetch call, safe DOM rendering
├── js/journeys.js                    # Gallery, suggestions, planner controls and pointer feedback
├── images/
│   ├── kerala.jpg                    # Opening landscape and Kerala destination card
│   ├── goa.jpg, manali.jpg           # Coast and mountain landscapes
│   ├── india-hero.jpg                # Jaipur landscape
│   └── image.jpg                     # Original starter image (preserved, not currently displayed)
├── trip-form.html                    # Legacy draft form (unreferenced, preserved for reference)
├── assets/                           # Favicon, DM Sans and Playfair Display fonts and licenses
├── backend/
│   ├── check_live.py                 # Optional end-to-end check against a running server
│   ├── requirements.txt
│   ├── .env.example                  # Variable names only — never put real keys here
│   ├── app/
│   │   ├── main.py                   # FastAPI app, CORS, static mounts, GET /api/health
│   │   ├── config.py                 # Environment variable loading
│   │   ├── schemas.py                # Pydantic request & response models
│   │   ├── routes/itineraries.py     # POST /api/v1/itineraries/generate
│   │   └── services/
│   │       ├── itinerary_generator.py
│   │       └── model_provider.py
│   └── tests/
│       ├── test_*.py                 # Automated API, validation, provider and fallback tests
│       └── preview_provider.py       # Isolated browser fixture for success and fallback
├── .gitignore
└── README.md
```

---

## Local Setup & Run Instructions

Tested with **Python 3.11.9** on Windows PowerShell.

### 1. (Optional) Create and activate a virtual environment

If you already have `fastapi`, `uvicorn`, `pydantic`, `httpx`, `python-dotenv`, and `pytest` installed globally, you can skip straight to Step 2. Otherwise:

```powershell
cd f:\TravelBuddy
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 2. Configure mode (optional)

Copy `backend\.env.example` to `backend\.env` if you want to customize settings:

```powershell
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Keep `backend\.env` private — `.gitignore` excludes it from version control.

Key settings:
- `AI_PROVIDER=demo` — Always use the offline rule-based planner (no API calls).
- `AI_PROVIDER=auto` *(default)* — Uses `OPENAI_API_KEY` if present, else `GEMINI_API_KEY` if present, else `demo`.
- `AI_PROVIDER=openai` — Uses any OpenAI-compatible API via `OPENAI_BASE_URL` and `OPENAI_MODEL` (default `gpt-4o-mini`). Works with OpenAI, Groq, OpenRouter, Ollama, etc.
- `AI_PROVIDER=gemini` — Uses the Gemini REST API with `GEMINI_API_KEY` and `GEMINI_MODEL` (default `gemini-3.5-flash-lite`).
- `ALLOW_DEMO_FALLBACK=true` — If a live AI request fails (timeout, invalid key, rate limit), return a clearly labeled fallback demo plan instead of an error page. Set to `false` to surface HTTP `502` error messages directly.

### 3. Run the app (one command)

From the project root (`f:\TravelBuddy`):

```powershell
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Then open:
- **App:** http://127.0.0.1:8000
- **Interactive API Docs (Swagger UI):** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/api/health

> To run strictly in offline demo mode for a single session in PowerShell:
> ```powershell
> $env:AI_PROVIDER="demo"; python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
> ```

---

## Gemini and Vercel

For local use, edit `backend/.env`. Set `AI_PROVIDER=gemini` and paste the key from [Google AI Studio](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=`. Save, restart the server and run `python backend/check_live.py`. Keep credentials out of the example file, source code and screenshots.

Deploy the repository root as **FastAPI**. Vercel loads `main.py` and installs the runtime packages from the root `requirements.txt`. The local setup in `backend/requirements.txt` adds the development server and tests.

In the Vercel project's Settings → Environment Variables, set `AI_PROVIDER` to `gemini` and save `GEMINI_API_KEY` as a server-side secret for Production. Redeploy after changing these settings. The deployed app cannot read your local `.env`. Check the itinerary's source badge after generation. A public generation endpoint can consume the project's API quota, so set provider limits before sharing it widely.

## API Reference

### `GET /api/health`

Reports the configured mode without sending a model request. **AI configured** means the server will try a provider. Only an itinerary response can confirm whether that request succeeded.

```json
{
  "status": "ok",
  "service": "TravelBuddy API",
  "active_mode": "demo",
  "configured_provider": "none",
  "fallback_enabled": true
}
```

### `POST /api/v1/itineraries/generate`

**Example Request:**

```json
{
  "destination": "Jaipur",
  "budget_inr": 15000,
  "days": 3,
  "travelers": 2,
  "trip_type": "friends",
  "interests": ["food", "history"],
  "pace": "balanced"
}
```

For `family` trips, you may also pass `"family_details": { "adults": 2, "children": 1, "seniors": 1 }`. When provided, the backend verifies that `adults + children + seniors == travelers`.

**Validation Rules (enforced on both frontend & backend):**
- `destination`: non-blank, 2–100 characters, must contain letters.
- `budget_inr`: positive whole rupees (capped at ₹10,00,00,000).
- `days`: whole integer, **1 to 14**.
- `travelers`: whole integer, **1 to 20** (`solo` must be `1`, `partner` must be `2`).
- `family_details`: non-negative integers totaling at least `1`.
- `interests`: optional subset of `food`, `history`, `nature`, `adventure`, `spirituality`, `shopping`.
- `pace`: `relaxed`, `balanced`, or `packed`.

**Example Response (trimmed):**

```json
{
  "destination": "Jaipur",
  "summary": "A balanced 3-day demo plan for Jaipur designed for 2 travelers (friends) focusing on food, history.",
  "days": [
    {
      "day": 1,
      "title": "Pink City Classics",
      "morning": "Walk past the facade of Hawa Mahal...",
      "afternoon": "Pause for a Rajasthani thali...",
      "evening": "Browse Bapu Bazaar...",
      "estimated_cost_inr": 4500
    }
  ],
  "estimated_total_inr": 14650,
  "budget_inr": 15000,
  "budget_status": "within_budget",
  "travelers": 2,
  "trip_type": "friends",
  "pace": "balanced",
  "interests": ["food", "history"],
  "generation_mode": "demo",
  "provider_label": "TravelBuddy demo planner (rule-based)",
  "fallback_used": false,
  "fallback_reason": null,
  "notice": "This demo pairs prewritten travel suggestions with your trip preferences.",
  "planning_notes": [
    "All costs are rough estimates in INR and may change; confirm transport, stay, and ticket prices before booking."
  ]
}
```

---

## Security & Quality Practices

- **No secrets in the browser:** API keys live only in backend environment variables and are never sent to HTML/CSS/JS.
- **No XSS via `innerHTML`:** `js/script.js` renders all user and server content with `document.createElement()` and `textContent`.
- **Restricted static mounts:** FastAPI mounts only `/css`, `/js`, `/images`, and `/assets`, so `backend/.env` and Python source files are never served over HTTP.
- **Explicit CORS allowlist:** Defaults to `http://127.0.0.1:8000` and `http://localhost:8000` (wildcard `*` is stripped).
- **Safe error handling:** Provider errors never leak API keys, internal prompts, or stack traces to the UI.
- **Header-based Gemini auth:** Gemini keys are sent via the `x-goog-api-key` header instead of a URL query string.

---

## Running Tests

```powershell
python -m pytest backend/tests -v
```

The test suite verifies health reporting, static-file isolation, demo generation math and exact day counts, unlisted Indian cities, Pydantic validation rules, mocked AI JSON parsing (including fenced code blocks), safe error handling without secret leaks, honest fallback behavior, and CORS restrictions.

### Verify a real itinerary

Start the normal app on port 8000. From a second terminal in the project root, run the following command. It sends one two-day Jaipur request and may use API credits.

```powershell
python backend/check_live.py
```

The check verifies the trip details, day sequence, activities, cost total and source. A demo response fails the AI check even when the HTTP status is 200. If you see `credit_balance_exhausted`, check [OpenAI API billing](https://platform.openai.com/settings/organization/billing/overview) for the account behind the configured key. Restart the app after changing environment variables. Run the check again once credits are available.

To verify intentional offline mode, start the app with `AI_PROVIDER=demo` and use `python backend/check_live.py --expect demo`. This option refuses to send a trip to a server reporting AI mode.

### Reproduce both UI states offline

Run `python -m backend.tests.preview_provider` and open http://127.0.0.1:8011/. A one-day Kochi trip receives a simulated successful reply. All other trips simulate exhausted credits. This separate test server uses dummy credentials. Stop it with Ctrl+C when finished.

---

## Notes on Starter Files

- `trip-form.html` was not referenced by any page or script in the project, so it was kept untouched as a legacy draft.
- `images/image.jpg` remains in the project as the original starter asset. The new Kerala, Goa and Manali images were created with the built-in image generator. See [the image prompts](IMAGE-PROMPTS.md) for details.
