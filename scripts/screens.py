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
        page.wait_for_timeout(5000)
        shot("flood-search")

    def overview():
        page.goto(URL)
        map_frame(page)
        shot("overview")

    step("lab", lab)
    step("heat", kind("heat", "Hotter days"))
    step("pollution", kind("pollution", "More pollution"))
    step("wind", kind("wind", "Wind, rain and PM2.5"))
    step("flood", flood)
    step("overview", overview)
    browser.close()
print("console errors:", sorted(set(problems))[:15])
