"""The assistant and the report, with made-up readings for all six cities."""
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nexora import ask, assistant, gemini, http, library, places, report, scenario, tools
from nexora.config import load_cities
from nexora.ml import predict, predict_air
from nexora.sources import metar, open_meteo
from nexora.store import save
from tests.test_core import rec

TOP = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
HOT = {"bengaluru": 27, "chennai": 31, "salem": 33, "mumbai": 30, "delhi": 17, "hyderabad": 29}


def weather(c, kind, rain=0.4):
    at = dict(city_id=c.id, location_id=f"{c.id}-m", location_name=c.name, latitude=c.latitude, longitude=c.longitude, source="open_meteo", data_type=kind)
    hours = range(1, 73) if kind == "forecast" else [0]
    names = (("temperature", "°C"), ("humidity", "%"), ("wind_speed", "km/h"), ("precipitation_1h" if kind == "forecast" else "precipitation_15min", "mm"))
    return [rec(**at, metric=m, unit=u, observed_at=TOP + timedelta(hours=h), retrieved_at=datetime.now(timezone.utc),
                value={"temperature": HOT.get(c.id.removesuffix("-place"), 25) + 4 * np.sin(h / 24 * 6.28), "humidity": 60, "wind_speed": 9 + h % 5}.get(m, rain))
            for h in hours for m, u in names]


@pytest.fixture
def city_data(monkeypatch):
    air = []
    for c in load_cities():
        if c.id == "salem":
            continue
        for k in range(3):
            at = dict(city_id=c.id, location_id=f"{c.id}{k}", location_name=f"{c.name} station {'ABC'[k]}", latitude=c.latitude + k / 50, longitude=c.longitude, unit="µg/m³")
            level = 150 + 20 * k if c.id == "delhi" else 40 + 10 * k
            air += [rec(**at, source="openaq", metric=m, value=v, t=datetime.now(timezone.utc) - timedelta(hours=2)) for m, v in (("pm25", level), ("pm10", level * 1.6), ("no2", 30))]
            air += [rec(**at, source="openaq_hours", metric=m, value=v, observed_at=TOP - timedelta(hours=h), retrieved_at=TOP)
                    for h in range(1, 40) for m, v in (("pm25_1h", level), ("pm10_1h", level * 1.6), ("no2_1h", 30))]
    save(air)
    monkeypatch.setattr(metar, "fetch", lambda cities, **k: [
        rec(city_id=c.id, location_id=c.airport, location_name=c.airport_name, metric=m, unit=u, value=v) for c in cities
        for m, u, v in (("temperature", "°C", HOT[c.id]), ("humidity", "%", 62), ("wind_speed", "km/h", 11.1), ("rain_reported", "yes/no", float(c.id == "mumbai")))])
    monkeypatch.setattr(open_meteo, "fetch", lambda cities, **k: [r for c in cities for kind in ("model_estimate", "forecast") for r in weather(c, kind)])
    t = pd.date_range(TOP - timedelta(hours=72), TOP + timedelta(hours=48), freq="h")
    monkeypatch.setattr(predict_air, "_weather", lambda c: pd.DataFrame({
        "time": t, "temperature_2m": 18.0, "relative_humidity_2m": 70.0, "wind_speed_10m": 6.0, "wind_direction_10m": 300.0,
        "cloud_cover": 10.0, "pressure_msl": 1016.0, "precipitation": 0.0}))
    ahead = pd.DataFrame({"best": 24 + np.arange(24) % 7, "rain_p": 0.12}, index=pd.date_range(TOP + timedelta(hours=1), periods=24, freq="h"))
    monkeypatch.setattr(predict, "outlook", lambda c: (SimpleNamespace(ahead=ahead), False))
    monkeypatch.setattr(places, "_nominatim", lambda *a: [])
    monkeypatch.setattr(places, "_photon", lambda *a: [])


# question, kind, city, place, and True where the app must say no
QUESTIONS = [
    ("How is the weather in Chennai?", "now", "chennai", "", False),
    ("Is it raining in Mumbai?", "now", "mumbai", "", False),
    ("How humid is it in Salem", "now", "salem", "", False),
    ("Tell me about Hitec City", "now", "hyderabad", "Hitec City", False),
    ("How is the air in Connaught Place?", "now", "delhi", "Connaught Place", False),
    ("Which area is most polluted in Delhi", "now", "delhi", "", False),
    ("Is it going to rain in Chennai tomorrow?", "forecast", "chennai", "", False),
    ("Do I need an umbrella today", "forecast", "bengaluru", "", False),
    ("Will it be hot in Salem tomorrow", "forecast", "salem", "", False),
    ("Is there a heatwave in Delhi", "forecast", "delhi", "", False),
    ("PM2.5 tomorrow in Bengaluru", "forecast", "bengaluru", "", False),
    ("Rain in the next 6 hours in Bandra", "forecast", "mumbai", "Bandra", False),
    ("Which city is hottest right now?", "compare", "bengaluru", "", False),
    ("Compare air in Delhi and Mumbai", "compare", "delhi", "", False),
    ("Will Velachery flood tomorrow?", "flood", "chennai", "Velachery", False),
    ("Which areas flood most in Mumbai", "flood", "mumbai", "", False),
    ("Old Madras Road flood risk", "flood", "bengaluru", "", False),
    ("What if Chennai gets 50% more rain for six hours?", "scenario", "chennai", "", False),
    ("Is Bellandur likely to flood if it rains 80 mm?", "scenario", "bengaluru", "Bellandur", False),
    ("What if Delhi reaches 45 degrees", "scenario", "delhi", "", False),
    ("Pollution up 40% in Delhi", "scenario", "delhi", "", False),
    ("Wind drops by half in Delhi", "scenario", "delhi", "", False),
    ("How do I get to Whitefield from Koramangala", "route", "bengaluru", "Koramangala", False),
    ("How many stations in Hyderabad", "coverage", "hyderabad", "", False),
    ("How accurate is your forecast", "accuracy", "bengaluru", "", False),
    ("What should I do if it floods in Kurla?", "advice", "mumbai", "Kurla", False),
    ("Is it safe to drive through water", "advice", "bengaluru", "", False),
    ("Is the air ok for my asthma", "advice", "bengaluru", "", False),
    ("What is GRAP stage 3", "advice", "delhi", "", False),
    ("Helpline number for Mumbai", "helpline", "mumbai", "", False),
    ("Water is entering my home in Velachery", "emergency", "chennai", "", False),
    ("Hello", "greeting", "bengaluru", "", False),
    ("What's the weather in Kolkata?", "other_city", "bengaluru", "", True),
    ("AQI in Pune", "other_city", "bengaluru", "", True),
    ("Weather in Timbuktu", "now", "bengaluru", "Timbuktu", True),
    ("Rain next week in Mumbai", "forecast", "mumbai", "", True),
    ("What was the temperature last year", "past", "bengaluru", "", True),
    ("Traffic on ORR now", "traffic", "bengaluru", "", True),
    ("Is MG Road closed", "closure", "bengaluru", "", True),
    ("How long from Chennai to Bengaluru", "route", "chennai", "Chennai", True),
    ("What if it rains 100 mm in Kolkata", "other_city", "bengaluru", "", True),
    ("Who won the cricket match", "unknown", "bengaluru", "", True),
]


@pytest.mark.parametrize("text,kind,city,place,no", QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_question(city_data, text, kind, city, place, no):
    a = assistant.reply(text, "bengaluru")
    q = a.question
    assert (q.kind, q.city, q.place) == (kind, city, place)
    assert a.refused == no and not a.held and "went wrong" not in a.title
    assert a.title and not re.search(r"\bnan\b", f"{a.title}{a.lines}{a.facts}")


def test_follow_up(city_data):
    q = None
    for text, want in (("How is the air in Delhi?", ("now", "delhi", "air")), ("and tomorrow?", ("forecast", "delhi", "air")),
                       ("what about Chennai?", ("forecast", "chennai", "air")), ("how about Velachery", ("forecast", "chennai", "air"))):
        q = assistant.reply(text, "bengaluru", q).question
        assert (q.kind, q.city, q.topic) == want
    assert q.place == "Velachery"


def test_a_number_without_a_source_is_held_back():
    q = ask.Question(text="how hot is it")
    facts = [tools.Fact("Temperature", "26 °C", "Observed", "Airport", "10:30")]
    assert not assistant.check(assistant.Answer(q, "It is 26 °C.", facts=facts)).held
    a = assistant.check(assistant.Answer(q, "It is 27 °C.", facts=facts))
    assert a.held and "27" not in a.title + "".join(a.lines) and a.facts == facts


def test_simulation_matches_the_scenario_lab(city_data):
    from tests.test_app import cards, show
    a = assistant.reply("What if Bellandur gets 80 mm of rain?", "bengaluru")
    at = show("views/scenario.py")
    at.text_input(key="lab-text").set_value("100 mm rain in Bellandur for 24 hours")
    at.button[0].click().run()
    lab = cards(at)["Score at Bellandur: your scenario"]   # both are past the amount where scores stop rising
    assert a.facts[3].value == lab


def test_scenario_limits():
    with pytest.raises(ValueError):
        ask.Scenario(kind="rain", values={"percent": 50, "extra_mm": 9999, "hours": 6})
    with pytest.raises(ValueError):
        ask.Scenario(kind="rain", values={"percent": 50})


def test_no_data_says_so():
    for text in ("How is the weather in Delhi", "air in Delhi", "rain tomorrow", "What if Chennai gets 50% more rain", "compare air in all cities"):
        a = assistant.reply(text, "bengaluru")
        assert not a.held and "went wrong" not in a.title and ("no " in a.title.lower() or "can't" in a.title)


def test_advice_search():
    assert "N95" in library.search("which mask should I wear", "air")[0].say
    assert "vehicle" in library.search("child in a parked car")[0].say.lower()
    assert not [p for p in library.search("grap stage", "air", "chennai", 50) if "GRAP" in p.source]
    assert all(p.url.startswith("https://") for p in library.passages())


def test_every_city_has_helplines():
    for c in load_cities():
        lines = library.helplines(c.id)
        assert lines[0]["number"] == "112" and len(lines) > 1 and all("url" in h for h in lines[1:])


# Gemini, never called for real in tests ------------------------------------------------------------------------

@pytest.fixture
def google(monkeypatch):
    sent = []

    def give(fields):
        def post(url, headers, json, timeout):
            sent.append((url, json))
            body = {"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(fields)}]}}]}
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)
        monkeypatch.setattr(http.session, "post", post)
        gemini._seen.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    gemini._used.clear()
    return SimpleNamespace(give=give, sent=sent)


def test_gemini_is_not_used_without_a_key(monkeypatch, google):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    google.give({"kind": "now"})
    assert assistant.ask("blah blah blah", "delhi").kind == "unknown" and not google.sent


def test_gemini_reads_what_the_rules_cannot(google):
    google.give({"kind": "forecast", "city": "chennai", "topic": "rain", "days_ahead": 1})
    q = assistant.ask("need my brolly at the marina kal?", "delhi")
    assert (q.kind, q.city, q.when, q.amount, q.read_by) == ("forecast", "chennai", "day", 1, "gemini")
    assistant.ask("need my brolly at the marina kal?", "delhi")
    assert len(google.sent) == 1 and "secret" not in google.sent[0][0] + json.dumps(google.sent[0][1])
    assert assistant.ask("weather in Delhi", "delhi").read_by == "rules" and len(google.sent) == 1


@pytest.mark.parametrize("fields", [
    {"kind": "scenario", "what_if": "rain", "amount": 500}, {"kind": "now", "place": "Atlantis"}, {"kind": "nonsense"}, {}, [1], {"kind": "route"}])
def test_gemini_cannot_add_anything(google, fields):
    google.give(fields)
    assert assistant.ask("blah blah 40 blah", "delhi").read_by == "rules"


def test_gemini_failure_and_daily_limit(monkeypatch, google):
    monkeypatch.setattr(gemini, "A_DAY", 1)
    google.give({"kind": "now", "city": "delhi"})
    assert assistant.ask("blah one", "delhi").read_by == "gemini"
    assert assistant.ask("blah two", "delhi").read_by == "rules"
    gemini._used.clear()
    monkeypatch.setattr(http.session, "post", lambda *a, **k: 1 / 0)
    assert assistant.ask("blah three", "delhi").kind == "unknown"


# Pages and report -----------------------------------------------------------------------------------------------

def test_ask_page_and_editing(city_data):
    from tests.test_app import show
    at = show("app.py").switch_page("views/ask.py").run()
    at.chat_input[0].set_value("What if Chennai gets 50% more rain for six hours?").run()
    assert not at.exception and any("50%" in m.value for m in at.markdown)
    slider = next(s for s in at.slider if "Extra rain" in s.label)
    slider.set_value(90).run()
    assert not at.exception and any("90 mm extra" in m.value for m in at.markdown)
    at.chat_input[0].set_value("weather in Kolkata").run()
    assert any("don't cover Kolkata" in m.value for m in at.markdown) and len(at.chat_message) == 4


@pytest.mark.parametrize("city", [c.id for c in load_cities()])
def test_report(city_data, city):
    c = tools.city_of(city)
    place = places.search("Bellandur", c)[0][0] if city == "bengaluru" else None
    pdf = report.build(c, place)
    assert pdf[:4] == b"%PDF" and len(pdf) > 10_000


def test_report_without_any_data():
    assert report.build(tools.city_of("salem"))[:4] == b"%PDF"


def test_report_page(city_data):
    from tests.test_app import show
    at = show("views/report.py", city="Salem")
    at.button[0].click().run()
    assert not at.exception and "Ready" in at.success[0].value


def test_settings_still_cover_every_slider():
    assert {k for s in scenario.settings().values() for k in s["sliders"]} <= {"percent", "extra_mm", "hours", "degrees", "days", "wind_percent", "rain_mm"}


def test_grap_answer_quotes_the_stage(city_data):
    a = assistant.reply("What is GRAP stage 3", "bengaluru")
    assert [x for x in a.lines if x.startswith("**Stage")][0].startswith("**Stage 3:**") and any("don't know which stage" in x for x in a.lines)


def test_emergency_puts_112_first_and_uses_the_right_city():
    a = assistant.reply("I am trapped in my car in flood water near Velachery", "delhi")
    assert a.title == "Call 112 now." and "1913" in a.lines[0]
