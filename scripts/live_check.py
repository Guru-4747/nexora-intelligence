"""Try every live source and page for real: python scripts/live_check.py"""
import base64
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

from nexora import assistant, http, live, maps, places, report  # noqa: E402
from nexora.config import load_cities  # noqa: E402
from nexora.ml import predict  # noqa: E402

PLACES = {"Bengaluru": "Koramangala", "Chennai": "T Nagar", "Salem": "Fairlands",
          "Mumbai": "Bandra", "Delhi": "Connaught Place", "Hyderabad": "Hitec City"}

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
    result, bad = predict.outlook(city)
    if bad or result is None or len(result.ahead) < 23:
        problems.append(f"{city.name}: model has {0 if result is None else len(result.ahead)} hours ahead")
    else:
        s = result.scored
        print(f"{'':10} model next 24 h {result.ahead['best'].min():.0f} to {result.ahead['best'].max():.0f} °C; "
              f"last 7 days ({len(s)} h) model {(s['model'] - s['temp']).abs().mean():.2f}, "
              f"raw {(s['fc_temp'] - s['temp']).abs().mean():.2f}")
    found, bad = places.search(PLACES[city.name], city)
    if not found:
        problems.append(f"{city.name}: place search found nothing (failed: {bad})")
    else:
        w, bad = places.weather_at(found[0], city)
        near = places.nearest(now[(now["city_id"] == city.id) & (now["metric"] == "pm25")], found[0])
        t = w[(w["metric"] == "temperature") & (w["data_type"] == "model_estimate")]["value"]
        print(f"{'':10} {found[0].name}: {t.iloc[0] if len(t) else 'no'} °C, nearest PM2.5 "
              + (f"{near['km'].iloc[0]:.1f} km" if len(near) else "none"))
        if t.empty:
            problems.append(f"{city.name}: no weather at the place")
    for page in ("app.py", "views/weather.py", "views/model.py", "views/flood.py", "views/health.py", "views/cities.py", "views/report.py"):
        at = AppTest.from_file(str(ROOT / page), default_timeout=60)
        at.session_state["city"] = city.name
        at.run()
        # The flood page always warns where its map is experimental; that is not a fault.
        bad = [e.value for e in [*at.exception, *at.warning] if "Experimental" not in str(e.value)]
        if bad:
            problems.append(f"{page} for {city.name}: {bad}")
    at = AppTest.from_file(str(ROOT / "views/place.py"), default_timeout=90)
    at.session_state["city"] = city.name
    at.run()
    box = next(b for b in at.selectbox if b.key.startswith("text-"))
    if PLACES[city.name] not in box.options:   # the test tool only accepts listed options
        box.options.append(PLACES[city.name])
    box.set_value(PLACES[city.name])
    at.button[0].click().run()
    print(f"{'':10} place page: " + "; ".join(f"{m.label} {m.value}" for m in at.metric))
    print(f"{'':10} {[m.value for m in at.markdown if 'out of 100' in m.value]} {[w.value[:90] for w in at.warning]}")
    if at.exception or len(at.metric) < 13 or not any('out of 100' in m.value for m in at.markdown):
        problems.append(f"place page for {city.name}: {len(at.metric)} cards, {[e.value for e in at.exception]}")
    at = AppTest.from_file(str(ROOT / "views/air.py"), default_timeout=60)
    at.session_state["city"] = city.name
    at.run()
    print(f"{'':10} air page: {[m.value for m in at.metric] or [i.value[:120] for i in at.info]} "
          f"{[w.value[:90] for w in at.warning]}")
    if at.exception:
        problems.append(f"air page for {city.name}: {[e.value for e in at.exception]}")
    for kind in ("rain", "heat", "pollution", "wind"):
        at = AppTest.from_file(str(ROOT / "views/scenario.py"), default_timeout=90)
        at.session_state["city"] = city.name
        at.run()
        at.radio(key="lab-kind").set_value(kind).run()
        print(f"{'':10} lab {kind}: " + ("; ".join(f"{m.label} {m.value}" for m in at.metric)
                                         or str([i.value[:110] for i in at.info])))
        if at.exception or not (at.metric or at.info):
            problems.append(f"scenario {kind} for {city.name}: {[e.value for e in at.exception]}")
    for mode in ("A route", "A closed road"):
        at = AppTest.from_file(str(ROOT / "views/roads.py"), default_timeout=90)
        at.session_state["city"], at.session_state["roads-mode"] = city.name, mode
        at.run()
        print(f"{'':10} roads: {at.subheader[0].value if at.subheader else ''} " + "; ".join(f"{m.label} {m.value}" for m in at.metric[:6])
              + f" {[w.value[:140] for w in at.warning]}")
        if at.exception or not at.metric:
            problems.append(f"roads page for {city.name}: {[e.value for e in at.exception]} {[w.value for w in at.warning]}")
    for text in (f"How is the weather in {city.name}?", f"Will it rain in {city.name} tomorrow?", f"How is the air in {city.name}?",
                 f"Is {PLACES[city.name]} likely to flood if it rains 80 mm?", f"{city.name} pollution up 40%"):
        a = assistant.reply(text, city.id)
        print(f"{'':10} ask: {text} -> {a.title} {' '.join(a.lines)[:160]}")
        if a.held or "went wrong" in a.title or (a.refused and city.id != "salem"):
            problems.append(f"ask, {text}: {a.title}")
    print(f"{'':10} report: {len(report.build(city)):,} bytes")
r = http.session.get(maps.STYLE, timeout=20)
if not r.ok:
    problems.append(f"map style: HTTP {r.status_code}")
answers = {}
for source in maps.SOURCES:
    r = http.session.get(source + ".js", timeout=20)
    same = "sha384-" + base64.b64encode(hashlib.sha384(r.content).digest()).decode() == maps.SRI
    answers[source] = f"HTTP {r.status_code}, {'right' if same else 'wrong'} file"
print("map library:", answers)
if not any("right" in a for a in answers.values()):
    problems.append(f"map library: {answers}")
print("\n".join(["PROBLEMS", *problems]) if problems else "Everything answered")
sys.exit(bool(problems))
