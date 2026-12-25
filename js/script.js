/**
 * TravelBuddy Frontend Controller
 *
 * Key design choices:
 * - Connects to FastAPI at POST /api/v1/itineraries/generate.
 * - Never inserts user-provided or model-provided text via innerHTML;
 *   all dynamic content is built with createElement() and textContent.
 * - Never silently substitutes missing inputs with default destinations or days.
 * - Mirrors backend validation rules on the client for fast, friendly feedback.
 */

(() => {
    "use strict";

    const MAX_DAYS = 14;
    const MAX_TRAVELERS = 20;
    const MAX_BUDGET = 100_000_000;
    const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : "";
    const GENERATE_ENDPOINT = `${API_BASE}/api/v1/itineraries/generate`;
    const HEALTH_ENDPOINT = `${API_BASE}/api/health`;

    const inrFormatter = new Intl.NumberFormat("en-IN", {
        maximumFractionDigits: 0,
    });

    const TRIP_TYPE_LABELS = {
        solo: "Solo",
        partner: "Partner",
        family: "Family",
        friends: "Friends",
    };

    const PACE_LABELS = {
        relaxed: "Relaxed",
        balanced: "Balanced",
        packed: "Packed",
    };

    const INTEREST_LABELS = {
        food: "Food",
        history: "History",
        nature: "Nature",
        adventure: "Adventure",
        spirituality: "Spirituality",
        shopping: "Shopping",
    };

    // DOM references
    const serverStatusBadge = document.getElementById("serverStatusBadge");
    const tripForm = document.getElementById("tripForm");
    const destinationInput = document.getElementById("destination");
    const budgetInput = document.getElementById("budget");
    const daysInput = document.getElementById("days");
    const travelersInput = document.getElementById("travelers");
    const travelersFieldWrap = document.getElementById("travelersFieldWrap");
    const tripTypeRadios = document.querySelectorAll('input[name="tripType"]');
    const quickChips = document.querySelectorAll(".quick-chip");
    const interestCheckboxes = document.querySelectorAll('input[name="interests"]');
    const paceRadios = document.querySelectorAll('input[name="pace"]');

    const familySection = document.getElementById("familySection");
    const adultsInput = document.getElementById("adults");
    const childrenInput = document.getElementById("children");
    const seniorsInput = document.getElementById("seniors");
    const totalTravelersEl = document.getElementById("totalTravelers");

    const generateBtn = document.getElementById("generateBtn");
    const btnSpinner = document.getElementById("btnSpinner");
    const btnLabel = document.getElementById("btnLabel");
    const idleButtonLabel = btnLabel.textContent;
    const resetBtn = document.getElementById("resetBtn");
    const retryBtn = document.getElementById("retryBtn");

    const formErrorBanner = document.getElementById("formErrorBanner");
    const errorBannerTitle = document.getElementById("errorBannerTitle");
    const errorBannerMessage = document.getElementById("errorBannerMessage");

    const fieldErrors = {
        destination: document.getElementById("destinationError"),
        budget: document.getElementById("budgetError"),
        days: document.getElementById("daysError"),
        tripType: document.getElementById("tripTypeError"),
        travelers: document.getElementById("travelersError"),
        family: document.getElementById("familyError"),
    };

    // Preview elements
    const previewReadiness = document.getElementById("previewReadiness");
    const previewDestination = document.getElementById("previewDestination");
    const previewBudget = document.getElementById("previewBudget");
    const previewDays = document.getElementById("previewDays");
    const previewType = document.getElementById("previewType");
    const previewTravelers = document.getElementById("previewTravelers");
    const previewPace = document.getElementById("previewPace");
    const previewInterests = document.getElementById("previewInterests");

    // Loading & Results elements
    const loadingSection = document.getElementById("loadingSection");
    const resultSection = document.getElementById("resultSection");
    const modeBadge = document.getElementById("modeBadge");
    const budgetStatusBadge = document.getElementById("budgetStatusBadge");
    const resultHeading = document.getElementById("resultHeading");
    const resultSummary = document.getElementById("resultSummary");
    const resultNotice = document.getElementById("resultNotice");
    const resultNoticeText = document.getElementById("resultNoticeText");
    const metricEstimatedTotal = document.getElementById("metricEstimatedTotal");
    const metricTargetBudget = document.getElementById("metricTargetBudget");
    const metricBudgetDelta = document.getElementById("metricBudgetDelta");
    const metricDays = document.getElementById("metricDays");
    const metricPace = document.getElementById("metricPace");
    const metricTravelers = document.getElementById("metricTravelers");
    const metricTripType = document.getElementById("metricTripType");
    const budgetMeterFill = document.getElementById("budgetMeterFill");
    const daysContainer = document.getElementById("daysContainer");
    const planningNotesList = document.getElementById("planningNotesList");
    const providerFooter = document.getElementById("providerFooter");
    const editTripBtn = document.getElementById("editTripBtn");
    const printPlanBtn = document.getElementById("printPlanBtn");

    let lastFriendsCount = "";
    let submittedTrip = null;
    let pendingRequest = null;
    let hasGenerationStatus = false;

    function setPlannerStatus(label, style) {
        serverStatusBadge.textContent = label;
        serverStatusBadge.className = `status-pill status-${style}`;
    }

    function formatINR(amount) {
        return `₹${inrFormatter.format(Math.round(amount))}`;
    }

    function getSelectedTripType() {
        const checked = document.querySelector('input[name="tripType"]:checked');
        return checked ? checked.value : "";
    }

    function getSelectedPace() {
        const checked = document.querySelector('input[name="pace"]:checked');
        return checked ? checked.value : "balanced";
    }

    function getSelectedInterests() {
        return Array.from(interestCheckboxes)
            .filter((box) => box.checked)
            .map((box) => box.value);
    }

    function parseWholeNumber(rawValue) {
        const trimmed = String(rawValue).trim();
        if (trimmed === "") return null;
        const num = Number(trimmed);
        if (!Number.isFinite(num) || !Number.isInteger(num)) return NaN;
        return num;
    }

    function getFamilyCounts() {
        const adults = parseWholeNumber(adultsInput.value);
        const children = parseWholeNumber(childrenInput.value);
        const seniors = parseWholeNumber(seniorsInput.value);
        return { adults, children, seniors };
    }

    function computeFamilyTotal() {
        const { adults, children, seniors } = getFamilyCounts();
        const safe = (v) => (v !== null && Number.isInteger(v) && v >= 0 ? v : 0);
        return safe(adults) + safe(children) + safe(seniors);
    }

    function setFieldError(key, message, inputEl) {
        const el = fieldErrors[key];
        if (!el) return;
        if (message) {
            el.textContent = message;
            el.hidden = false;
            if (inputEl) inputEl.setAttribute("aria-invalid", "true");
        } else {
            el.textContent = "";
            el.hidden = true;
            if (inputEl) inputEl.removeAttribute("aria-invalid");
        }
    }

    function clearAllFieldErrors() {
        setFieldError("destination", "", destinationInput);
        setFieldError("budget", "", budgetInput);
        setFieldError("days", "", daysInput);
        setFieldError("tripType", "", tripTypeRadios[0]);
        setFieldError("travelers", "", travelersInput);
        setFieldError("family", "", adultsInput);
        childrenInput.removeAttribute("aria-invalid");
        seniorsInput.removeAttribute("aria-invalid");
    }

    function hideErrorBanner() {
        formErrorBanner.hidden = true;
        errorBannerMessage.textContent = "";
        retryBtn.hidden = true;
    }

    function showErrorBanner(title, message, allowRetry = false) {
        errorBannerTitle.textContent = title;
        errorBannerMessage.textContent = message;
        retryBtn.hidden = !allowRetry;
        formErrorBanner.hidden = false;
        formErrorBanner.scrollIntoView({ block: "nearest" });
    }

    function updateQuickChipHighlight() {
        const current = destinationInput.value.trim().toLowerCase();
        quickChips.forEach((chip) => {
            const target = chip.dataset.destination.toLowerCase();
            const selected = current !== "" && current === target;
            chip.classList.toggle("is-active", selected);
            chip.setAttribute("aria-selected", String(selected));
        });
    }

    function syncTravelerControls(tripType) {
        setFieldError("tripType", "", tripTypeRadios[0]);
        setFieldError("travelers", "", travelersInput);
        setFieldError("family", "", adultsInput);

        if (tripType === "solo") {
            familySection.hidden = true;
            travelersFieldWrap.hidden = true;
            travelersInput.value = "1";
            travelersInput.disabled = true;
        } else if (tripType === "partner") {
            familySection.hidden = true;
            travelersFieldWrap.hidden = true;
            travelersInput.value = "2";
            travelersInput.disabled = true;
        } else if (tripType === "family") {
            familySection.hidden = false;
            travelersFieldWrap.hidden = true;
            const total = computeFamilyTotal();
            totalTravelersEl.textContent = String(total);
            travelersInput.value = total > 0 ? String(total) : "";
            travelersInput.disabled = true;
        } else if (tripType === "friends") {
            familySection.hidden = true;
            travelersFieldWrap.hidden = false;
            travelersInput.disabled = false;
            travelersInput.value = lastFriendsCount;
        } else {
            familySection.hidden = true;
            travelersFieldWrap.hidden = true;
            travelersInput.disabled = false;
        }

        updatePreview();
    }

    function buildPayloadIfValid({ showErrors = true } = {}) {
        if (showErrors) {
            clearAllFieldErrors();
            hideErrorBanner();
        }

        let firstInvalidEl = null;
        const markInvalid = (key, message, inputEl) => {
            if (showErrors) {
                setFieldError(key, message, inputEl);
                if (!firstInvalidEl && inputEl) firstInvalidEl = inputEl;
            }
        };

        let isValid = true;

        const destination = destinationInput.value.replace(/\s+/g, " ").trim();
        const destinationLength = Array.from(destination).length;
        if (!destination) {
            isValid = false;
            markInvalid("destination", "Please enter a destination in India.", destinationInput);
        } else if (destinationLength < 2 || !/\p{L}/u.test(destination)) {
            isValid = false;
            markInvalid(
                "destination",
                "Enter a place name with at least 2 characters, such as Jaipur.",
                destinationInput
            );
        } else if (destinationLength > 100) {
            isValid = false;
            markInvalid("destination", "Use a place name of up to 100 characters.", destinationInput);
        }

        const daysValue = parseWholeNumber(daysInput.value);
        if (daysValue === null) {
            isValid = false;
            markInvalid("days", "Please enter the number of days.", daysInput);
        } else if (Number.isNaN(daysValue) || daysValue < 1 || daysValue > MAX_DAYS) {
            isValid = false;
            markInvalid(
                "days",
                `Please enter a whole number between 1 and ${MAX_DAYS} days.`,
                daysInput
            );
        }

        const budgetValue = parseWholeNumber(budgetInput.value);
        if (budgetValue === null) {
            isValid = false;
            markInvalid("budget", "Please enter your total trip budget in rupees.", budgetInput);
        } else if (Number.isNaN(budgetValue) || budgetValue < 1) {
            isValid = false;
            markInvalid("budget", "Enter at least ₹1 in whole rupees.", budgetInput);
        } else if (budgetValue > MAX_BUDGET) {
            isValid = false;
            markInvalid("budget", "Budget cannot exceed ₹10,00,00,000.", budgetInput);
        }

        const tripType = getSelectedTripType();
        if (!tripType) {
            isValid = false;
            markInvalid("tripType", "Please choose who you are travelling with.", tripTypeRadios[0]);
        }

        let travelersCount = 0;
        let familyDetails = null;

        if (tripType === "solo") {
            travelersCount = 1;
        } else if (tripType === "partner") {
            travelersCount = 2;
        } else if (tripType === "family") {
            const { adults, children, seniors } = getFamilyCounts();
            if (
                adults === null ||
                children === null ||
                seniors === null ||
                Number.isNaN(adults) ||
                Number.isNaN(children) ||
                Number.isNaN(seniors) ||
                adults < 0 ||
                children < 0 ||
                seniors < 0
            ) {
                isValid = false;
                markInvalid(
                    "family",
                    "Enter non-negative whole numbers for adults, children, and seniors.",
                    adultsInput
                );
            } else {
                travelersCount = adults + children + seniors;
                if (travelersCount < 1) {
                    isValid = false;
                    markInvalid(
                        "family",
                        "A family trip must include at least 1 traveler.",
                        adultsInput
                    );
                } else if (travelersCount > MAX_TRAVELERS) {
                    isValid = false;
                    markInvalid(
                        "family",
                        `Maximum supported group size is ${MAX_TRAVELERS} travelers.`,
                        adultsInput
                    );
                } else {
                    familyDetails = { adults, children, seniors };
                }
            }
        } else if (tripType === "friends") {
            const parsed = parseWholeNumber(travelersInput.value);
            if (parsed === null) {
                isValid = false;
                markInvalid("travelers", "Please enter how many friends are travelling.", travelersInput);
            } else if (Number.isNaN(parsed) || parsed < 1 || parsed > MAX_TRAVELERS) {
                isValid = false;
                markInvalid(
                    "travelers",
                    `Enter a whole number between 1 and ${MAX_TRAVELERS} travelers.`,
                    travelersInput
                );
            } else {
                travelersCount = parsed;
            }
        }

        if (!isValid) {
            if (showErrors && firstInvalidEl) {
                firstInvalidEl.focus();
            }
            return null;
        }

        const payload = {
            destination,
            budget_inr: budgetValue,
            days: daysValue,
            travelers: travelersCount,
            trip_type: tripType,
            interests: getSelectedInterests(),
            pace: getSelectedPace(),
        };

        if (familyDetails) {
            payload.family_details = familyDetails;
        }

        return payload;
    }

    function updatePreview() {
        const destination = destinationInput.value.replace(/\s+/g, " ").trim();
        if (destination) {
            previewDestination.textContent = destination;
            previewDestination.classList.remove("is-empty");
        } else {
            previewDestination.textContent = "Not entered yet";
            previewDestination.classList.add("is-empty");
        }

        const budgetNum = parseWholeNumber(budgetInput.value);
        if (budgetNum >= 1 && budgetNum <= MAX_BUDGET) {
            previewBudget.textContent = formatINR(budgetNum);
            previewBudget.classList.remove("is-empty");
        } else {
            previewBudget.textContent = "Not entered yet";
            previewBudget.classList.add("is-empty");
        }

        const daysNum = parseWholeNumber(daysInput.value);
        if (daysNum >= 1 && daysNum <= MAX_DAYS) {
            previewDays.textContent = daysNum === 1 ? "1 day" : `${daysNum} days`;
            previewDays.classList.remove("is-empty");
        } else {
            previewDays.textContent = "Not entered yet";
            previewDays.classList.add("is-empty");
        }

        const tripType = getSelectedTripType();
        if (tripType) {
            previewType.textContent = TRIP_TYPE_LABELS[tripType];
            previewType.classList.remove("is-empty");
        } else {
            previewType.textContent = "Not selected";
            previewType.classList.add("is-empty");
        }

        if (tripType === "solo") {
            previewTravelers.textContent = "1 traveler";
            previewTravelers.classList.remove("is-empty");
        } else if (tripType === "partner") {
            previewTravelers.textContent = "2 travelers";
            previewTravelers.classList.remove("is-empty");
        } else if (tripType === "family") {
            const total = computeFamilyTotal();
            totalTravelersEl.textContent = String(total);
            if (total > 0 && total <= MAX_TRAVELERS) {
                const { adults, children, seniors } = getFamilyCounts();
                const parts = [];
                if (adults > 0) parts.push(`${adults} ${adults === 1 ? "adult" : "adults"}`);
                if (children > 0) parts.push(`${children} ${children === 1 ? "child" : "children"}`);
                if (seniors > 0) parts.push(`${seniors} ${seniors === 1 ? "senior" : "seniors"}`);
                previewTravelers.textContent = parts.join(", ");
                previewTravelers.classList.remove("is-empty");
            } else {
                previewTravelers.textContent = total > MAX_TRAVELERS ? "Up to 20 travelers" : "Add travelers";
                previewTravelers.classList.add("is-empty");
            }
        } else if (tripType === "friends" || travelersInput.value) {
            const friendsNum = parseWholeNumber(travelersInput.value);
            if (friendsNum >= 1 && friendsNum <= MAX_TRAVELERS) {
                previewTravelers.textContent =
                    friendsNum === 1 ? "1 traveler" : `${friendsNum} travelers`;
                previewTravelers.classList.remove("is-empty");
            } else {
                previewTravelers.textContent = "Enter group size";
                previewTravelers.classList.add("is-empty");
            }
        } else {
            previewTravelers.textContent = "Not set";
            previewTravelers.classList.add("is-empty");
        }

        previewPace.textContent = PACE_LABELS[getSelectedPace()];

        const interests = getSelectedInterests();
        previewInterests.replaceChildren();
        if (interests.length > 0) {
            previewInterests.classList.remove("is-empty");
            interests.forEach((interest) => {
                const chip = document.createElement("span");
                chip.className = "mini-tag";
                chip.textContent = INTEREST_LABELS[interest] || interest;
                previewInterests.appendChild(chip);
            });
        } else {
            previewInterests.textContent = "General sightseeing";
            previewInterests.classList.add("is-empty");
        }

        const currentTrip = buildPayloadIfValid({ showErrors: false });
        // An itinerary or error belongs only to the details it was requested for.
        if (submittedTrip && submittedTrip !== JSON.stringify(currentTrip)) {
            clearSubmittedTrip();
        }
        const ready = currentTrip !== null;
        previewReadiness.textContent = ready ? "Ready to plan" : "Incomplete";
        previewReadiness.classList.toggle("readiness-ready", ready);
        previewReadiness.classList.toggle("readiness-pending", !ready);

        updateQuickChipHighlight();
    }

    function clearSubmittedTrip() {
        pendingRequest?.abort();
        pendingRequest = null;
        submittedTrip = null;
        setLoadingState(false);
        resultSection.hidden = true;
        hideErrorBanner();
    }

    function setLoadingState(loading) {
        generateBtn.disabled = loading;
        document.getElementById("startPlanning").disabled = loading;
        tripForm.setAttribute("aria-busy", String(loading));
        btnSpinner.hidden = !loading;
        btnLabel.textContent = loading ? "Planning your trip…" : idleButtonLabel;

        if (loading) {
            loadingSection.hidden = false;
            resultSection.hidden = true;
            loadingSection.scrollIntoView({ block: "nearest" });
        } else {
            loadingSection.hidden = true;
        }
    }

    function createSlotRow(label, text) {
        const row = document.createElement("div");
        row.className = "slot-row";

        const timeEl = document.createElement("span");
        timeEl.className = "slot-time";
        timeEl.textContent = label;

        const textEl = document.createElement("p");
        textEl.className = "slot-text";
        textEl.textContent = text;

        row.append(timeEl, textEl);
        return row;
    }

    function renderItinerary(data) {
        const isAI = data.generation_mode === "ai" && !data.fallback_used;
        const source = isAI ? "AI itinerary" : data.fallback_used ? "Demo fallback" : "Demo itinerary";
        // Health reports configuration. Only the generation response identifies the source.
        hasGenerationStatus = true;
        setPlannerStatus(`Last plan · ${source}`, isAI ? "ai" : "demo");
        modeBadge.textContent = source;
        modeBadge.className = `mode-badge ${isAI ? "mode-ai" : "mode-demo"}`;

        if (data.budget_status === "within_budget") {
            budgetStatusBadge.textContent = "Within budget estimate";
            budgetStatusBadge.className = "budget-badge budget-within";
        } else if (data.budget_status === "near_budget") {
            budgetStatusBadge.textContent = "Slightly above budget estimate";
            budgetStatusBadge.className = "budget-badge budget-near";
        } else {
            budgetStatusBadge.textContent = "Over budget estimate";
            budgetStatusBadge.className = "budget-badge budget-over";
        }

        resultHeading.textContent = `${data.days.length}-day plan for ${data.destination}`;
        resultSummary.textContent = data.summary;

        if (data.notice) {
            resultNoticeText.textContent = data.notice;
            resultNotice.className = `alert ${
                data.fallback_used || !isAI ? "alert-warning" : "alert-info"
            }`;
            resultNotice.hidden = false;
        } else {
            resultNotice.hidden = true;
        }

        metricEstimatedTotal.textContent = formatINR(data.estimated_total_inr);
        metricTargetBudget.textContent = formatINR(data.budget_inr);

        const diff = data.budget_inr - data.estimated_total_inr;
        if (diff >= 0) {
            metricBudgetDelta.textContent = `~${formatINR(diff)} buffer left`;
        } else {
            metricBudgetDelta.textContent = `~${formatINR(Math.abs(diff))} above target`;
        }

        metricDays.textContent =
            data.days.length === 1 ? "1 day" : `${data.days.length} days`;
        metricPace.textContent = `${PACE_LABELS[data.pace] || data.pace} pace`;

        metricTravelers.textContent =
            data.travelers === 1 ? "1 traveler" : `${data.travelers} travelers`;
        metricTripType.textContent = TRIP_TYPE_LABELS[data.trip_type] || data.trip_type;

        const pct = Math.min(100, Math.round((data.estimated_total_inr / data.budget_inr) * 100));
        budgetMeterFill.style.width = `${pct}%`;
        budgetMeterFill.className = "budget-meter-fill";
        if (data.budget_status === "near_budget") {
            budgetMeterFill.classList.add("near");
        } else if (data.budget_status === "over_budget") {
            budgetMeterFill.classList.add("over");
        }

        // Build day cards safely via createElement + textContent
        daysContainer.replaceChildren();
        data.days.forEach((day) => {
            const card = document.createElement("section");
            card.className = "day-card";

            const header = document.createElement("div");
            header.className = "day-card-header";

            const titleWrap = document.createElement("div");
            const dayTag = document.createElement("span");
            dayTag.className = "day-label";
            dayTag.textContent = `Day ${day.day}`;

            const dayTitle = document.createElement("h4");
            dayTitle.className = "day-title";
            dayTitle.textContent = day.title;

            titleWrap.append(dayTag, dayTitle);

            const costBadge = document.createElement("span");
            costBadge.className = "day-cost";
            costBadge.textContent = `~${formatINR(day.estimated_cost_inr)}`;

            header.append(titleWrap, costBadge);

            const slots = document.createElement("div");
            slots.className = "day-slots";
            slots.append(
                createSlotRow("Morning", day.morning),
                createSlotRow("Afternoon", day.afternoon),
                createSlotRow("Evening", day.evening)
            );

            card.append(header, slots);
            daysContainer.appendChild(card);
        });

        planningNotesList.replaceChildren();
        data.planning_notes.forEach((note) => {
            const li = document.createElement("li");
            li.textContent = note;
            planningNotesList.appendChild(li);
        });

        providerFooter.textContent = `Source: ${data.provider_label}`;
        resultSection.hidden = false;
        resultHeading.tabIndex = -1;
        resultHeading.focus({ preventScroll: true });
        resultSection.scrollIntoView({ block: "start" });
    }

    function applyServerValidationErrors(errorPayload) {
        const list = Array.isArray(errorPayload?.errors) ? errorPayload.errors : [];
        let mapped = false;
        list.forEach((item) => {
            const field = item.field || "";
            const msg = item.message || "Invalid value.";
            if (field === "destination") {
                setFieldError("destination", msg, destinationInput);
                mapped = true;
            } else if (field === "budget_inr") {
                setFieldError("budget", msg, budgetInput);
                mapped = true;
            } else if (field === "days") {
                setFieldError("days", msg, daysInput);
                mapped = true;
            } else if (field === "travelers") {
                if (getSelectedTripType() === "family") {
                    setFieldError("family", msg, adultsInput);
                } else {
                    setFieldError("travelers", msg, travelersInput);
                }
                mapped = true;
            } else if (field.startsWith("family_details")) {
                setFieldError("family", msg, adultsInput);
                mapped = true;
            }
        });
        const topMessage =
            errorPayload?.detail || "Please review the highlighted fields and try again.";
        showErrorBanner(
            mapped ? "Please check your trip details" : "Request could not be accepted",
            topMessage,
            false
        );
    }

    async function submitTrip(payload) {
        if (pendingRequest) return;
        const controller = new AbortController();
        pendingRequest = controller;
        submittedTrip = JSON.stringify(payload);
        hideErrorBanner();
        setLoadingState(true);

        let response, body;
        try {
            response = await fetch(GENERATE_ENDPOINT, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: submittedTrip,
                signal: controller.signal,
            });

            body = await response.json().catch(() => null);
        } catch {
            if (controller.signal.aborted) return;
            showErrorBanner(
                "We couldn’t reach TravelBuddy",
                window.location.protocol === "file:"
                    ? "Open TravelBuddy at http://127.0.0.1:8000 to plan your trip."
                    : "Check your connection and try again. Your trip details are still here.",
                true
            );
            return;
        } finally {
            // A canceled request must never clear the loading state of a newer one.
            if (pendingRequest === controller) {
                pendingRequest = null;
                setLoadingState(false);
            }
        }

        if (controller.signal.aborted) return;
        if (response.status === 422) {
            applyServerValidationErrors(body);
        } else if (!response.ok) {
            const providerError = response.status === 502 && typeof body?.detail === "string";
            if (providerError) {
                hasGenerationStatus = true;
                setPlannerStatus("AI unavailable", "offline");
            }
            showErrorBanner(
                "We couldn’t plan this trip",
                providerError ? body.detail : "The planner is temporarily unavailable. Your trip details are still here.",
                true
            );
        } else if (
            !Array.isArray(body?.days) ||
            !["ai", "demo"].includes(body.generation_mode) ||
            typeof body.fallback_used !== "boolean" ||
            (body.generation_mode === "ai" && body.fallback_used) ||
            body.days.length !== payload.days ||
            body.days.some((day) => !day?.title || !day.morning || !day.afternoon || !day.evening) ||
            !Array.isArray(body.planning_notes)
        ) {
            showErrorBanner(
                "Your itinerary is incomplete",
                "We couldn’t put together every day of your trip. Please try again.",
                true
            );
        } else {
            renderItinerary(body);
        }
    }

    async function checkServerHealth() {
        try {
            const response = await fetch(HEALTH_ENDPOINT);
            if (!response.ok) throw new Error("health_error");
            const data = await response.json();
            if (hasGenerationStatus) return;
            if (data.active_mode === "ai") {
                setPlannerStatus("AI configured", "neutral");
            } else {
                setPlannerStatus("Demo planner", "demo");
            }
        } catch {
            if (!hasGenerationStatus) setPlannerStatus("Planner offline", "offline");
        }
    }

    // Event bindings
    tripTypeRadios.forEach((radio) => {
        radio.addEventListener("change", () => syncTravelerControls(radio.value));
    });

    quickChips.forEach((chip) => {
        chip.addEventListener("click", () => {
            destinationInput.value = chip.dataset.destination || "";
            destinationInput.dispatchEvent(new Event("input", { bubbles: true }));
        });
    });

    destinationInput.addEventListener("input", () => {
        setFieldError("destination", "", destinationInput);
        updatePreview();
    });

    budgetInput.addEventListener("input", () => {
        setFieldError("budget", "", budgetInput);
        updatePreview();
    });

    daysInput.addEventListener("input", () => {
        setFieldError("days", "", daysInput);
        updatePreview();
    });

    travelersInput.addEventListener("input", () => {
        if (!travelersInput.disabled) {
            lastFriendsCount = travelersInput.value;
        }
        setFieldError("travelers", "", travelersInput);
        updatePreview();
    });

    [adultsInput, childrenInput, seniorsInput].forEach((input) => {
        input.addEventListener("input", () => {
            setFieldError("family", "", adultsInput);
            const total = computeFamilyTotal();
            totalTravelersEl.textContent = String(total);
            travelersInput.value = total > 0 ? String(total) : "";
            updatePreview();
        });
    });

    interestCheckboxes.forEach((box) => box.addEventListener("change", updatePreview));
    paceRadios.forEach((radio) => radio.addEventListener("change", updatePreview));

    tripForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const payload = buildPayloadIfValid({ showErrors: true });
        if (!payload) return;
        submitTrip(payload);
    });

    retryBtn.addEventListener("click", () => {
        tripForm.requestSubmit();
    });

    resetBtn.addEventListener("click", () => {
        clearSubmittedTrip();
        tripForm.reset();
        lastFriendsCount = travelersInput.value;
        totalTravelersEl.textContent = String(computeFamilyTotal());
        clearAllFieldErrors();
        syncTravelerControls(getSelectedTripType());
        destinationInput.focus();
    });

    editTripBtn.addEventListener("click", () => {
        destinationInput.focus({ preventScroll: true });
        document.getElementById("planner").scrollIntoView({ block: "start" });
    });

    printPlanBtn.addEventListener("click", () => {
        window.print();
    });

    // A browser can restore radio buttons and field values when navigating back.
    function restoreFormState() {
        const tripType = getSelectedTripType();
        if (!tripType || tripType === "friends") lastFriendsCount = travelersInput.value;
        syncTravelerControls(tripType);
    }

    restoreFormState();
    window.addEventListener("pageshow", restoreFormState);
    checkServerHealth();
})();
