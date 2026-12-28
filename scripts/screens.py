"""Opens the running app in a browser with real map tiles and saves screenshots.

    streamlit run app.py --server.headless true &  python scripts/screens.py OUTPUT_FOLDER
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT, URL = Path(sys.argv[1]), "http://localhost:8501"
OUT.mkdir(parents=True, exist_ok=True)
problems = []


def map_frame(page):
    box = page.locator("iframe").first
    box.wait_for(timeout=90_000)
    box.scroll_into_view_if_needed()
    frame = box.element_handle().content_frame()
    frame.wait_for_function("window.nexoraReady === true", timeout=60_000)
    frame.wait_for_function("window.nexoraMap.areTilesLoaded()", timeout=60_000)
    page.wait_for_timeout(1500)
    return box, frame


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    page = browser.new_page(viewport={"width": 1360, "height": 1000})
    page.on("response", lambda r: problems.append(f"{r.status} {r.url[:160]}") if r.status >= 400 else None)
    page.on("console", lambda m: problems.append(m.text[:300]) if m.type == "error" else None)

    def shot(name):
        page.screenshot(path=str(OUT / f"{name}.png"))
        print(name, flush=True)

    def step(name, do):
        try:
            do()
        except Exception as e:
            print("FAILED", name, str(e)[:500], flush=True)
            shot(f"failed-{name}")

    def lab():
        page.goto(f"{URL}/scenario")
        box = page.get_by_label("Type a scenario")
        box.wait_for(timeout=90_000)
        box.fill("100 mm rain in Bellandur for 6 hours")
        box.press("Enter")
        page.get_by_text("Understood").wait_for(timeout=90_000)
        page.wait_for_timeout(4000)
        shot("lab-typed")
        _, f = map_frame(page)
        shot("lab-rain-place")
        f.evaluate("window.nexoraMap.jumpTo({center: [77.60, 12.95], zoom: 11})")
        page.wait_for_timeout(3500)
        f.click("#go")
        f.click("#go")
        page.wait_for_timeout(3800)
        shot("lab-rain-city")

    def kind(name, label):
        def do():
            page.get_by_text(label, exact=True).first.click()
            page.wait_for_timeout(5000)
            map_frame(page)
            shot(f"lab-{name}")
        return do

    def flood():
        page.goto(f"{URL}/flood")
        _, f = map_frame(page)
        shot("flood")
        f.evaluate("window.nexoraMap.jumpTo({center: [77.6446, 12.9116], zoom: 16})")
        f.wait_for_function("window.nexoraMap.areTilesLoaded()", timeout=60_000)
        page.wait_for_timeout(2500)
        shot("flood-close")
        f.fill("#find input", "Forum Mall")
        f.click("#find form button")
        f.wait_for_selector("#hits li button", timeout=20_000)
        f.click("#hits li button")
        page.wait_for_timeout(6000)
        f.evaluate("window.nexoraMap.triggerRepaint()")
        page.wait_for_timeout(2500)
        shot("flood-search")
        f.evaluate("window.nexoraMap.panBy([0, -120], {animate: false})")
        page.wait_for_timeout(3000)
        shot("flood-search-moved")
        print("search map canvas", f.evaluate("(() => { const c = window.nexoraMap.getCanvas(); return [c.width, c.height, window.nexoraMap.areTilesLoaded()] })()"))

    def place():
        page.goto(f"{URL}/place")
        box = page.get_by_role("combobox", name="Area, landmark")
        box.wait_for(timeout=90_000)
        box.click()
        page.keyboard.type("Koramangala", delay=50)
        page.wait_for_timeout(1000)
        shot("place-suggest")
        page.keyboard.press("Enter")
        page.get_by_role("button", name="Search").first.click()
        page.get_by_text("On the map").wait_for(timeout=120_000)
        page.wait_for_timeout(3000)
        map_frame(page)
        shot("place")

    def chennai():
        page.goto(f"{URL}/scenario")
        box = page.get_by_label("Type a scenario")
        box.wait_for(timeout=90_000)
        box.fill("heavy rain in chennai")
        box.press("Enter")
        page.get_by_text("Chennai Scenario Lab").wait_for(timeout=90_000)
        page.wait_for_timeout(5000)
        map_frame(page)
        shot("lab-chennai")
        page.mouse.wheel(0, 720)
        page.wait_for_timeout(2500)
        shot("lab-chennai-table")

    def overview():
        page.goto(URL)
        map_frame(page)
        shot("overview")

    def suggestions():
        page.goto(f"{URL}/roads")
        page.get_by_text("Quickest way").first.wait_for(timeout=90_000)
        map_frame(page)
        page.wait_for_timeout(2500)
        shot("route-map")
        page.evaluate("window.scrollTo(0, 0)")
        box = page.get_by_role("combobox", name="From")
        box.click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("bell", delay=80)
        page.wait_for_timeout(1500)
        shot("route-suggest")
        page.keyboard.press("Enter")
        page.wait_for_timeout(9000)
        shot("route-picked")
        page.get_by_text("Bellandur to Whitefield").first.wait_for(timeout=5000)
        _, f = map_frame(page)
        f.click("#find input")
        f.type("#find input", "phoe", delay=80)
        page.wait_for_timeout(2500)
        shot("map-suggest")

    def closure():
        page.goto(f"{URL}/roads")
        box = page.get_by_label("Type what you want")
        box.wait_for(timeout=90_000)
        box.fill("Bandra Worli Sea Link closed near Bandra mumbai, from Bandra to Worli")
        box.press("Enter")
        page.get_by_text("Mumbai routes and closures").wait_for(timeout=90_000)
        page.wait_for_timeout(9000)
        map_frame(page)
        page.wait_for_timeout(2500)
        shot("roads-trip")

    def ask():
        page.goto(f"{URL}/ask")
        box = page.get_by_placeholder("For example: will it rain")
        box.wait_for(timeout=90_000)
        page.wait_for_timeout(1500)
        shot("ask-empty")
        for text, wait in (("What if Bellandur gets 80 mm of rain?", "What I understood"), ("How is the air in Connaught Place?", "Connaught Place is"),
                           ("What's the weather in Kolkata?", "I don't cover Kolkata")):
            box.fill(text)
            box.press("Enter")
            page.get_by_text(wait).first.wait_for(timeout=90_000)
            page.wait_for_timeout(2500)
            shot("ask-" + text.split()[-1].strip("?").lower())
        page.set_viewport_size({"width": 400, "height": 850})
        page.wait_for_timeout(2000)
        shot("ask-phone")
        page.set_viewport_size({"width": 1360, "height": 1000})

    def report():
        page.goto(f"{URL}/report")
        page.get_by_role("button", name="Make the report").click(timeout=90_000)
        page.get_by_text("Ready.").wait_for(timeout=90_000)
        shot("report")
        with page.expect_download() as d:
            page.get_by_role("button", name="Download the PDF").click()
        d.value.save_as(str(OUT / "report.pdf"))

    def health():
        page.goto(f"{URL}/health")
        page.get_by_text("The last 48 hours").wait_for(timeout=90_000)
        page.wait_for_timeout(3000)
        page.set_viewport_size({"width": 1360, "height": 2300})
        page.wait_for_timeout(1500)
        shot("health")
        page.set_viewport_size({"width": 1360, "height": 1000})

    def phone():
        """Every page on a phone, and whether anything is wider than the screen."""
        context = browser.new_context(**p.devices["Pixel 7"])
        small = context.new_page()
        for name in ("", "ask", "place", "air", "weather", "flood", "scenario", "roads", "model", "health", "report"):
            small.goto(f"{URL}/{name}")
            small.locator("h1").first.wait_for(timeout=90_000)
            small.wait_for_timeout(7000)
            wide = small.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            small.screenshot(path=str(OUT / f"phone-{name or 'overview'}.png"))
            print("phone", name or "overview", "ok" if wide <= 1 else f"TOO WIDE by {wide}px",
                  "ERROR ON PAGE" if small.locator("[data-testid=stException]").count() else "", flush=True)
        context.close()

    def every():
        """Each page from top to bottom, with its map loaded."""
        for name in ("", "cities", "weather", "flood", "air", "scenario", "roads", "ask", "report", "model", "health"):
            page.set_viewport_size({"width": 1536, "height": 1000})
            page.goto(f"{URL}/{name}")
            page.locator("h1").first.wait_for(timeout=90_000)
            page.wait_for_timeout(4000)
            page.set_viewport_size({"width": 1536, "height": 1900})
            try:
                if page.locator("iframe").count():
                    map_frame(page)
            except Exception as e:
                print("MAP NOT READY", name, str(e)[:200], flush=True)
            page.wait_for_timeout(4500)
            page.evaluate("window.scrollTo(0, 0)")
            shot(f"full-{name or 'overview'}")
            if page.locator("[data-testid=stException]").count():
                print("ERROR ON PAGE", name, flush=True)
        page.set_viewport_size({"width": 1360, "height": 1000})

    step("every", every)
    step("health", health)
    step("phone", phone)
    step("ask", ask)
    step("report", report)
    step("suggestions", suggestions)
    step("roads", closure)
    step("lab", lab)
    step("heat", kind("heat", "Hotter days"))
    step("pollution", kind("pollution", "More pollution"))
    step("wind", kind("wind", "Wind, rain and PM2.5"))
    step("flood", flood)
    step("overview", overview)
    step("place", place)
    step("chennai", chennai)
    browser.close()
print("console errors:", sorted(set(problems))[:15])
