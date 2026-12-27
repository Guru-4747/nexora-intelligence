"""Try every live source and page for real: python scripts/live_check.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

from nexora import http, live  # noqa: E402
from nexora.config import load_cities  # noqa: E402

problems = []
now, down = live.snapshot()
if down:
    problems.append(f"no answer from {down}")
for city in load_cities():
    week, week_down = live.measured_week(city)
    fc, fc_down = live.forecast(city)
    temps = week[week["metric"] == "temperature"]
    days = (temps["observed_at"].max() - temps["observed_at"].min()).days if len(temps) else 0
    hours = int((fc["metric"] == "temperature").sum())
    stations = now[(now["city_id"] == city.id) & (now["source"] == "openaq")]["location_id"].nunique()
    print(f"{city.name:10} {len(temps):4} readings over {days} days, {hours} forecast hours, {stations} air stations")
    if week_down or fc_down or days < 6 or hours < 70:
        problems.append(f"{city.name} is incomplete")
    for page in ("app.py", "views/weather.py"):
        at = AppTest.from_file(str(ROOT / page), default_timeout=60)
        at.session_state["city"] = city.name
        at.run()
        if at.exception or at.warning:
            problems.append(f"{page} for {city.name}: {[e.value for e in [*at.exception, *at.warning]]}")
for style in ("positron", "dark-matter"):
    r = http.session.get(f"https://basemaps.cartocdn.com/gl/{style}-gl-style/style.json", timeout=10)
    if not r.ok:
        problems.append(f"map style {style}: HTTP {r.status_code}")
print("\n".join(["PROBLEMS", *problems]) if problems else "Everything answered")
sys.exit(bool(problems))
