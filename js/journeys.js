// Cover gallery, destination picker and progressive disclosure for the trip form.
(() => {
    "use strict";

    const $ = (selector) => document.querySelector(selector);
    const all = (selector) => Array.from(document.querySelectorAll(selector));
    const header = $(".site-header");
    const menu = $(".menu-toggle");
    const mobile = matchMedia("(max-width: 790px)");
    const hero = $(".hero");
    const scenes = all(".landscape");
    const indicators = all("[data-slide]");
    const planner = $("#planner");
    const form = $("#tripForm");
    const details = $("#tripDetails");
    const destination = $("#destination");
    const group = $("#chooseGroup");
    const start = $("#startPlanning");
    const suggestions = $("#suggestions");
    const cities = all(".quick-chip");
    const previewPhoto = $("#previewPhoto");
    let scene = 0;

    function toggleMenu(open) {
        menu.setAttribute("aria-expanded", String(open));
        menu.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
        header.classList.toggle("menu-open", open);
    }

    menu.addEventListener("click", () => toggleMenu(!header.classList.contains("menu-open")));
    mobile.addEventListener("change", () => toggleMenu(false));
    document.addEventListener("click", (event) => {
        if (!menu.contains(event.target)) toggleMenu(false);
    });
    header.addEventListener("focusout", (event) => {
        if (event.relatedTarget && !header.contains(event.relatedTarget)) toggleMenu(false);
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && header.classList.contains("menu-open")) {
            toggleMenu(false);
            menu.focus();
        }
    });

    const destinations = $("#destinations");
    const how = $("#how-it-works");
    const navLinks = all("#mainNav a");
    function syncNavigation() {
        const marker = header.offsetHeight + 48;
        const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
        const section = how.getBoundingClientRect().top <= marker || atEnd ? "#how-it-works"
            : destinations.getBoundingClientRect().top <= marker ? "#destinations"
            : planner.getBoundingClientRect().top <= marker ? "#planner" : "#top";
        header.classList.toggle("is-scrolled", window.scrollY > 46);
        for (const link of navLinks) {
            if (link.hash === section) link.setAttribute("aria-current", "location");
            else link.removeAttribute("aria-current");
        }
    }
    window.addEventListener("scroll", syncNavigation, { passive: true });
    window.addEventListener("resize", syncNavigation);
    syncNavigation();

    function showScene(index) {
        scene = (index + scenes.length) % scenes.length;
        scenes.forEach((image, i) => {
            image.classList.toggle("is-current", i === scene);
            image.setAttribute("aria-hidden", String(i !== scene));
            indicators[i].setAttribute("aria-pressed", String(i === scene));
        });
        const { place, city } = scenes[scene].dataset;
        $("#sceneNumber").textContent = String(scene + 1).padStart(2, "0");
        $("#scenePlace").textContent = place;
        $(".scene-place").setAttribute("aria-label", "Plan a trip to " + city + " · " + place);
        syncSummary();
    }
    for (const button of all("[data-step]")) {
        button.addEventListener("click", () => showScene(scene + Number(button.dataset.step)));
    }
    indicators.forEach((button, index) => button.addEventListener("click", () => showScene(index)));
    $(".gallery-controls").addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        showScene(scene + (event.key === "ArrowRight" ? 1 : -1));
        if (event.target.matches("[data-slide]")) indicators[scene].focus({ preventScroll: true });
    });
    let touchStart;
    hero.addEventListener("touchstart", (event) => {
        touchStart = event.touches.length === 1 && !event.target.closest("button") ? event.touches[0] : null;
    }, { passive: true });
    hero.addEventListener("touchend", (event) => {
        if (!touchStart) return;
        const dx = event.changedTouches[0].clientX - touchStart.clientX;
        const dy = event.changedTouches[0].clientY - touchStart.clientY;
        if (Math.abs(dx) > 52 && Math.abs(dx) > Math.abs(dy) * 1.5) showScene(scene + (dx < 0 ? 1 : -1));
        touchStart = null;
    }, { passive: true });

    // All entry points use the same form controls and validation as the full planner.
    function syncSummary() {
        const radio = form.querySelector('input[name="tripType"]:checked');
        const count = $("#travelers").valueAsNumber;
        const groupName = radio?.labels[0].querySelector(".option-title").textContent;
        group.classList.toggle("has-party", Boolean(radio));
        $("#groupSummary").textContent = radio
            ? groupName + (count > 0 && count <= 20 && Number.isInteger(count) ? " · " + count : "")
            : "Who's going?";

        const name = destination.value.trim().toLowerCase();
        const photo = name ? scenes.find((item) => item.dataset.city.toLowerCase() === name) : scenes[scene];
        previewPhoto.parentElement.hidden = !photo;
        if (photo && previewPhoto.src !== photo.src) previewPhoto.src = photo.src;
    }

    function revealDetails() {
        closeSuggestions();
        details.hidden = false;
        start.removeAttribute("aria-expanded");
        start.querySelector("span").textContent = "Generate trip";
        syncSummary();
    }
    function openPlanner(chooseGroup = false) {
        revealDetails();
        const target = chooseGroup ? form.querySelector('input[name="tripType"]:checked') || $("#solo") : planner;
        target.focus({ preventScroll: true });
        if (chooseGroup) target.closest("fieldset").scrollIntoView({ block: "center" });
        else planner.scrollIntoView({ block: "start" });
    }
    planner.tabIndex = -1;
    for (const link of all("[data-open-planner]")) {
        link.addEventListener("click", (event) => {
            event.preventDefault();
            toggleMenu(false);
            openPlanner();
        });
    }
    group.addEventListener("click", () => openPlanner(true));
    start.addEventListener("click", () => {
        if (details.hidden) openPlanner();
        else form.requestSubmit();
    });
    // Pressing Enter in the first row should offer the remaining choices first.
    form.addEventListener("submit", (event) => {
        if (!details.hidden) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        openPlanner(true);
    }, true);
    form.addEventListener("input", syncSummary);
    form.addEventListener("change", syncSummary);
    form.addEventListener("reset", () => queueMicrotask(syncSummary));
    window.addEventListener("pageshow", syncSummary);
    $("#editTripBtn").addEventListener("click", revealDetails);
    $("#resetBtn").addEventListener("click", () => {
        closeSuggestions();
        details.hidden = true;
        start.setAttribute("aria-expanded", "false");
        start.querySelector("span").textContent = "Plan my trip";
        planner.scrollIntoView({ block: "start" });
    });
    function choosePlace(city) {
        destination.value = city;
        destination.dispatchEvent(new Event("input", { bubbles: true }));
        openPlanner();
    }
    $(".scene-place").addEventListener("click", () => choosePlace(scenes[scene].dataset.city));
    for (const card of all(".postcard")) {
        card.addEventListener("click", () => choosePlace(card.dataset.city));
    }
    $("#surprise").addEventListener("click", () => {
        const choices = cities.filter((option) => option.dataset.destination.toLowerCase() !== destination.value.trim().toLowerCase());
        choosePlace(choices[Math.floor(Math.random() * choices.length)].dataset.destination);
    });

    // Destination suggestions support typing a place outside the curated list.
    let highlighted = null;
    function highlightCity(option) {
        highlighted = option;
        for (const city of cities) city.setAttribute("aria-selected", String(city === option));
        if (option) {
            destination.setAttribute("aria-activedescendant", option.id);
            option.scrollIntoView({ block: "nearest", behavior: "instant" });
        } else {
            destination.removeAttribute("aria-activedescendant");
        }
    }
    function closeSuggestions() {
        suggestions.hidden = true;
        destination.setAttribute("aria-expanded", "false");
        highlightCity(null);
    }
    function filterSuggestions() {
        const term = destination.value.toLowerCase().trim();
        for (const city of cities) city.hidden = !city.dataset.destination.toLowerCase().includes(term);
        const matches = cities.filter((city) => !city.hidden);
        if (!matches.length) return closeSuggestions();
        const box = destination.parentElement.getBoundingClientRect();
        suggestions.classList.toggle("opens-above", box.bottom + 270 > innerHeight && box.top > header.offsetHeight + 270);
        suggestions.hidden = false;
        suggestions.scrollTop = 0;
        destination.setAttribute("aria-expanded", "true");
        highlightCity(null);
    }
    destination.addEventListener("focus", filterSuggestions);
    destination.addEventListener("click", filterSuggestions);
    destination.addEventListener("input", () => {
        if (document.activeElement === destination) filterSuggestions();
    });
    destination.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            closeSuggestions();
        } else if (event.key === "Enter" && highlighted) {
            event.preventDefault();
            highlighted.click();
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (suggestions.hidden) filterSuggestions();
            const options = cities.filter((city) => !city.hidden);
            if (!options.length) return;
            const step = event.key === "ArrowDown" ? 1 : -1;
            const current = highlighted ? options.indexOf(highlighted) : step === 1 ? -1 : 0;
            highlightCity(options[(current + step + options.length) % options.length]);
        }
    });
    suggestions.addEventListener("mousedown", (event) => event.preventDefault());
    suggestions.addEventListener("click", (event) => {
        if (!event.target.closest(".quick-chip")) return;
        destination.focus({ preventScroll: true });
        closeSuggestions();
    });
    $(".destination-field").addEventListener("focusout", (event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) closeSuggestions();
    });
    document.addEventListener("pointerdown", (event) => {
        if (!suggestions.hidden && !event.target.closest(".destination-field")) closeSuggestions();
    });
    for (const field of all(".trip-field:not(button)")) {
        field.addEventListener("click", (event) => {
            if (event.target === field) field.querySelector("input").focus();
        });
    }
    showScene(0);
    if (location.hash === "#planner") openPlanner();
    else if (form.querySelector('input[name="tripType"]:checked')) revealDetails();

    // The native pointer stays in place. Only the trailing ring and background move.
    const motion = matchMedia("(prefers-reduced-motion: no-preference)");
    const mouse = matchMedia("(hover: hover) and (pointer: fine)");
    const halo = $(".pointer-halo");
    const scenery = $(".scenery");
    const litControls = ".btn-primary, .header-cta, .shuffle-button, .circle-button";
    let x = 0, y = 0, cursorX = 0, cursorY = 0;
    let panX = 0, panY = 0, targetX = 0, targetY = 0;
    let frame = 0;
    function animatePointer() {
        frame = 0;
        cursorX += (x - cursorX) * .23;
        cursorY += (y - cursorY) * .23;
        panX += (targetX - panX) * .065;
        panY += (targetY - panY) * .065;
        halo.style.translate = `${cursorX}px ${cursorY}px`;
        scenery.style.setProperty("--pan-x", panX + "px");
        scenery.style.setProperty("--pan-y", panY + "px");
        // Stop when the motion has settled, even if the cursor remains over the image.
        if (Math.abs(x-cursorX) + Math.abs(y-cursorY) + Math.abs(targetX-panX) + Math.abs(targetY-panY) > .12) {
            frame = requestAnimationFrame(animatePointer);
        }
    }
    function clearPointer() {
        cancelAnimationFrame(frame);
        frame = 0;
        halo.className = "pointer-halo";
        panX = panY = targetX = targetY = 0;
        scenery.style.removeProperty("--pan-x");
        scenery.style.removeProperty("--pan-y");
    }
    document.addEventListener("pointermove", (event) => {
        if (event.pointerType !== "mouse" || !motion.matches || !mouse.matches) return;
        x = event.clientX;
        y = event.clientY;
        if (!halo.classList.contains("is-visible")) {
            cursorX = x;
            cursorY = y;
        }
        const overHero = hero.contains(event.target);
        const overInput = event.target.closest("input[type=text], input[type=number]");
        halo.classList.toggle("is-visible", !overInput);
        halo.classList.toggle("on-cover", overHero || !!event.target.closest(".postcard,.site-header:not(.is-scrolled),footer"));
        halo.classList.toggle("is-link", !!event.target.closest("button,a,label"));
        targetX = overHero ? (0.5 - x / innerWidth) * 14 : 0;
        targetY = overHero ? (0.5 - y / innerHeight) * 10 : 0;
        const control = event.target.closest(litControls);
        if (control) {
            const rect = control.getBoundingClientRect();
            control.style.setProperty("--light-x", (x - rect.left) + "px");
            control.style.setProperty("--light-y", (y - rect.top) + "px");
        }
        if (!frame) frame = requestAnimationFrame(animatePointer);
    }, { passive: true });
    document.addEventListener("pointerdown", (event) => {
        if (!motion.matches || event.button !== 0) return;
        halo.classList.add("is-down");
        const button = event.target.closest(litControls);
        if (!button || button.disabled) return;
        const wave = document.createElement("span");
        const rect = button.getBoundingClientRect();
        wave.className = "click-wave";
        wave.setAttribute("aria-hidden", "true");
        wave.style.left = (event.clientX - rect.left - 7) + "px";
        wave.style.top = (event.clientY - rect.top - 7) + "px";
        wave.addEventListener("animationend", () => wave.remove(), { once: true });
        button.append(wave);
    });
    document.addEventListener("pointerup", () => halo.classList.remove("is-down"));
    document.addEventListener("pointercancel", clearPointer);
    document.documentElement.addEventListener("pointerleave", clearPointer);
    window.addEventListener("blur", clearPointer);
    document.addEventListener("keydown", clearPointer);
    motion.addEventListener("change", clearPointer);
    mouse.addEventListener("change", clearPointer);
    if ("IntersectionObserver" in window && motion.matches) {
        const reveal = new IntersectionObserver((entries) => {
            for (const item of entries) {
                if (!item.isIntersecting) continue;
                item.target.classList.add("reveal-in");
                reveal.unobserve(item.target);
            }
        });
        for (const selector of [".postcard", ".info-card"]) {
            all(selector).forEach((card, i) => {
                card.style.setProperty("--delay", (i * 65) + "ms");
                if (card.getBoundingClientRect().top > innerHeight) reveal.observe(card);
            });
        }
    }
})();
