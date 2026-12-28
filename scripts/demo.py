"""Records the captioned demo video of the running app: python scripts/demo.py OUTPUT_FOLDER

Needs a screen of 1920 by 1080 (Xvfb is fine), ffmpeg and Playwright. Each scene is loaded first and filmed after, so
the video has no waiting. The app on screen is the real one, with live data.
"""
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT, URL = Path(sys.argv[1]), "http://localhost:8501"
OUT.mkdir(parents=True, exist_ok=True)
CAPTION, FONT = OUT / "caption.txt", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
ENCODE = ["-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-video_track_timescale", "15360"]
scenes, top = [], 0   # top: height of the browser's own bar, which is not filmed


def say(text: str, seconds: float = 0) -> None:
    new = CAPTION.with_suffix(".new")
    assert len(text) <= 98, f"too long for one line: {text}"
    new.write_text(text)
    new.replace(CAPTION)
    if seconds:
        time.sleep(seconds)


class Film:
    """Films the screen while the block runs, with the caption under it."""

    def __init__(self, name):
        self.path, self.part = OUT / f"{name}.mp4", OUT / f"{name}.part.mp4"

    def __enter__(self):
        style = f"drawtext=fontfile={FONT}:textfile={CAPTION}:reload=1:fontcolor=white:fontsize=33:x=(w-text_w)/2:y=960+(120-text_h)/2"
        self.run = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-draw_mouse", "0", "-framerate", "30", "-video_size", "1920x960",
                                     "-i", f":99+0,{top}", "-vf", f"pad=1920:1080:0:0:color=0x10231e,{style}", *ENCODE, str(self.part)], stdin=subprocess.PIPE)
        time.sleep(0.6)

    def __exit__(self, kind, *_):
        self.run.communicate(b"q")
        if kind is None and self.run.returncode == 0:
            self.part.replace(self.path)
            scenes.append(self.path)


def card(name: str, title: str, lines: str, seconds: float) -> None:
    def draw(text, i, y, size, color, bold=""):
        file = OUT / f"{name}-{i}.txt"
        file.write_text(text)
        return f"drawtext=fontfile={FONT.replace('Sans.', f'Sans{bold}.')}:textfile={file}:fontcolor={color}:fontsize={size}:x=(w-text_w)/2:y={y}"
    words = ",".join([draw(title, 0, 380, 84, "white", "-Bold"), *(draw(x, i, 500 + 62 * i, 38, "0xbfe8dc") for i, x in enumerate(lines.split("\n"), 1) if x)])
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=0x10231e:s=1920x1080:r=30:d={seconds}", "-vf",
                    words, *ENCODE, str(OUT / f"{name}.mp4")], check=True)
    scenes.append(OUT / f"{name}.mp4")


def film(page) -> None:
    def go(path, ready):
        page.goto(f"{URL}/{path}")
        page.get_by_text(ready).first.wait_for(timeout=90_000)
        settle()

    def settle(seconds=2.0):
        page.locator("[data-testid=stStatusWidget]").wait_for(state="hidden", timeout=90_000)
        page.wait_for_timeout(int(seconds * 1000))

    def map_ready():
        box = page.locator("iframe").first
        box.wait_for(timeout=90_000)
        frame = box.element_handle().content_frame()
        frame.wait_for_function("window.nexoraReady === true && window.nexoraMap.areTilesLoaded()", timeout=90_000)
        return box, frame

    def to(target, gap=90, seconds=1.6):
        """Scroll smoothly until the target is near the top."""
        target.evaluate("""(el, [gap, ms]) => new Promise(done => {
            let box = el.parentElement; while (box && !(box.scrollHeight > box.clientHeight + 5 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
            if (!box) return done(); const from = box.scrollTop, by = el.getBoundingClientRect().top - gap, t0 = performance.now();
            const step = t => { const k = Math.min((t - t0) / ms, 1), e = k < .5 ? 2*k*k : 1 - Math.pow(-2*k + 2, 2) / 2; box.scrollTop = from + by * e; k < 1 ? requestAnimationFrame(step) : done() };
            requestAnimationFrame(step) })""", [gap, int(seconds * 1000)])

    def city(name):
        page.get_by_role("combobox", name="City").click()
        page.get_by_role("option", name=name, exact=True).click()
        page.get_by_role("heading", name=name).first.wait_for(timeout=60_000)
        settle()

    # 1. Live values
    go("", "Where the readings come from")
    map_ready()
    say("Every value shows where it came from, when it was measured, and how old it is.")
    with Film("1-live"):
        time.sleep(7)
        say("Live, Delayed or Stale. Observed by an instrument, or estimated by a model.", 5)
        to(page.get_by_text("Where the readings come from"))
        say("Airport reports and air-quality stations, on a street map.", 6)

    # All six cities
    go("cities", "Side by side")
    map_ready()
    say("Six cities side by side: temperature, air quality, rain and how much data arrived.")
    with Film("1b-cities"):
        time.sleep(6)
        to(page.get_by_text("Side by side"))
        time.sleep(4)

    # 2. No data is said plainly
    go("", "Where the readings come from")
    city("Salem")
    say("Salem has no air-quality station. The app says so instead of guessing.")
    with Film("2-salem"):
        time.sleep(1.5)
        to(page.get_by_text("No station within").first, 330)
        time.sleep(6)

    # 3. The model
    go("model", "The full test")
    city("Bengaluru")
    say("A machine-learning model corrects tomorrow's temperature forecast at each airport.")
    with Film("3-model"):
        time.sleep(6)
        to(page.locator(".js-plotly-plot").first)
        time.sleep(3)
        to(page.get_by_text("The last 7 days, scored live"))
        say("It is scored live against what really happened.", 5)
        to(page.get_by_text("The full test"))
        say("On 20,812 unseen hours it missed by 0.87 °C on average. The raw forecast missed by 1.31 °C.", 8)

    # 4. Scenario Lab
    go("scenario", "What people can do")
    say("The Scenario Lab: type a what-if and compare it with today.")
    with Film("4-lab"):
        box = page.get_by_label("Type a scenario")
        box.press_sequentially("100 mm rain in Bellandur for 6 hours", delay=55)
        box.press("Enter")
        page.get_by_text("Understood").wait_for(timeout=60_000)
        time.sleep(2)
        to(page.get_by_text("Rain in 24 hours: today"))
        time.sleep(4)
    frame_box, frame = map_ready()
    with Film("4-lab-map"):
        say("Areas darken where water could collect. This ranks land. It is not a flood forecast.")
        to(frame_box, 30)
        time.sleep(2)
        frame.click("#go")
        frame.click("#go")
        time.sleep(11)

    # 5. Roads
    go("roads", "Quickest way")
    page.get_by_label("Type what you want").fill("close Outer Ring Road near Bellandur")
    page.get_by_label("Type what you want").press("Enter")
    page.wait_for_timeout(4000)
    settle()
    frame_box, _ = map_ready()
    say("Shut a road, and see the way round, the extra time and the journeys it affects.")
    with Film("5-roads"):
        time.sleep(5)
        to(frame_box, 30)
        time.sleep(8)

    # 6. The assistant
    go("ask", "Try one of these")
    say("Or just ask. Every number in the answer comes from the app's own data.")
    box = page.get_by_placeholder("For example: will it rain")
    with Film("6-ask"):
        box.press_sequentially("What if Bellandur gets 80 mm of rain?", delay=55)
        box.press("Enter")
        page.get_by_text("What I understood").wait_for(timeout=60_000)
        time.sleep(7)
        say("It says no when it has nothing to go on.")
        box.press_sequentially("What's the weather in Kolkata?", delay=55)
        box.press("Enter")
        page.get_by_text("I don't cover Kolkata").wait_for(timeout=60_000)
        time.sleep(5)

    # 7. Report and data health
    go("report", "Make the report")
    say("One press makes a PDF report with a flood map, advice, helplines and sources.")
    with Film("7-report"):
        time.sleep(2)
        page.get_by_role("button", name="Make the report").click()
        page.get_by_text("Ready.").wait_for(timeout=60_000)
        time.sleep(4)
    go("health", "How good the models are")
    say("Data health: every hour saved, every hour missed, and every model's test score.")
    with Film("8-health"):
        time.sleep(4)
        to(page.get_by_text("The last 48 hours"))
        time.sleep(6)
        to(page.get_by_text("How good the models are"))
        time.sleep(5)


card("0-title", "NEXORA INTELLIGENCE", "Live weather, air quality and flood-prone areas\nfor Bengaluru, Chennai, Salem, Mumbai, Delhi and Hyderabad", 4)
with sync_playwright() as p:
    browser = p.chromium.launch(headless=False, args=["--kiosk", "--window-size=1536,864", "--force-device-scale-factor=1.25", "--window-position=0,0", "--hide-scrollbars", "--use-gl=angle",
                                                      "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
                                ignore_default_args=["--enable-automation"])
    page = browser.new_context(no_viewport=True).new_page()
    page.goto(URL)
    seen = page.evaluate("[window.outerHeight, window.innerHeight, window.devicePixelRatio]")
    top = round((seen[0] - seen[1]) * seen[2])
    print("window", seen, "bar", top)
    assert top + 960 <= 1080 and page.evaluate("window.innerWidth * window.devicePixelRatio") == 1920, "the window does not fit the film"
    try:
        film(page)
    except Exception:
        page.screenshot(path=str(OUT / "failed.png"))
        raise
    browser.close()
card("9-end", "Try it yourself", "nexora-intelligence-yxkxcgwmnxc2ru2aervwzv.streamlit.app\ngithub.com/Guru-4747/nexora-intelligence\n\nAn educational prototype, not an official warning service", 5)
(OUT / "list.txt").write_text("".join(f"file '{s.name}'\n" for s in scenes))
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(OUT / "list.txt"), "-c", "copy", "-movflags", "+faststart", str(OUT / "nexora-demo.mp4")], check=True)
print("scenes", [s.name for s in scenes])
