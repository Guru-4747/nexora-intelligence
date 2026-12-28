"""Scenario Lab: same inputs give the same result, and no change gives the baseline."""
import json

import numpy as np
import pandas as pd
import pytest

from nexora import aqi, flood, maps, places, scenario, store, typed
from nexora.config import load_cities
from nexora.ml import predict_air
from nexora.sources import open_meteo
from tests.test_air import END, city_hours, hours, weather
from tests.test_app import ago, cards, choose, show
from tests.test_core import rec

NOW = pd.Timestamp("2026-06-01T00:00Z")
DAY = pd.Series(1.0, index=pd.date_range("2026-06-01T01:00Z", periods=48, freq="h"))


def rain_total(*a):
    return pytest.approx(scenario.rain_hours(*a).sum())


def test_rain_change_covers_only_the_chosen_hours():
    assert rain_total(DAY, NOW, 0, 0, 24) == 24
    assert rain_total(DAY, NOW, 50, 0, 24) == 36
    assert rain_total(DAY, NOW, 100, 10, 6) == 24 + 6 + 10
    assert rain_total(DAY, NOW, -100, 0, 24) == 0


@pytest.mark.parametrize("f,rh,expected", [(80, 40, 80), (90, 70, 105), (96, 65, 121), (100, 50, 118), (110, 40, 136)])
def test_heat_index_matches_the_published_chart(f, rh, expected):
    assert scenario.heat_index((f - 32) / 1.8, rh) * 1.8 + 32 == pytest.approx(expected, abs=1.3)


def test_heat_keeps_the_moisture_and_starts_from_the_forecast():
    d = pd.DataFrame({"temperature": 30.0, "humidity": 60.0}, index=DAY.index)
    same, hot = scenario.hotter(d, NOW, 0, 1), scenario.hotter(d, NOW, 3, 1)
    assert len(same) == 24 and (same["temperature"] == 30).all() and (same["humidity"] == 60).all()
    assert (hot["temperature"] == 33).all() and hot["humidity"].between(49, 52).all()
    assert (hot["feels"] > same["feels"]).all()
    assert [scenario.heat_level((f - 32) / 1.8) for f in (75, 85, 95, 110, 130)] == [n for _, n in scenario.HEAT]


def test_pollution_uses_the_aqi_rule_and_no_change_is_the_baseline():
    base = aqi.stations(store.to_frame(hours(pm25=75, pm10=80, no2=20)), END)
    same, more = scenario.polluted(base, 0), scenario.polluted(base, 100)
    assert (same["aqi"].iloc[0], same["category"].iloc[0]) == (base["aqi"].iloc[0], "Moderate")
    assert more["pm25_24h"].iloc[0] == 150 and more["pm10_24h"].iloc[0] == 155
    assert more["aqi"].iloc[0] == round(aqi.sub_index("pm25", 150)) and base["aqi"].iloc[0] == 150


def test_no_weather_change_gives_exactly_the_same_pm25_forecast():
    w = weather()
    runs = [predict_air.forecast(city_hours(), scenario.changed_weather(w, END, p, mm), END, "delhi")["model"].to_numpy()
            for p, mm in ((0, 0), (0, 0), (-80, 0), (100, 0))]
    original = predict_air.forecast(city_hours(), w, END, "delhi")["model"].to_numpy()
    assert np.array_equal(runs[0], original) and np.array_equal(runs[0], runs[1])
    assert runs[2].mean() > original.mean() > runs[3].mean()
    past = w["time"] <= END
    assert scenario.changed_weather(w, END, 50, 20)[past].equals(w[past])


def test_warns_outside_what_the_model_learned():
    assert scenario.outside_learned("delhi", weather(), END) == []
    assert len(scenario.outside_learned("delhi", scenario.changed_weather(weather(), END, 100, 60), END)) == 2


def test_every_scenario_is_described():
    s = scenario.settings()
    assert all(v["sources"] and v["advice"] and v["formula"] and v["readiness"] for v in s.values())
    assert set(s["wind"]["learned"]) == {c.id for c in load_cities() if predict_air.info(c.id)}


def page(city, kind=None, place=None):
    at = show("views/scenario.py", city=city)
    if kind:
        at.radio(key="lab-kind").set_value(kind).run()
    if place:
        choose(at, next(b.key for b in at.selectbox if b.key.startswith("lab-place")), place).run()
    assert not at.exception
    return at


@pytest.fixture
def full(monkeypatch):
    def forecast(cities):
        return [rec(city_id=c.id, source="open_meteo", data_type="forecast", location_id="c", metric=m, unit=u, value=v,
                    observed_at=ago(hours=-h), retrieved_at=ago(minutes=1)) for c in cities for h in range(1, 73)
                for m, u, v in (("temperature", "°C", 30), ("humidity", "%", 60), ("precipitation_1h", "mm", 1))]
    more = [r.model_copy(update={"city_id": "delhi", "latitude": 28.6, "longitude": 77.2, "location_id": "S0"})
            for r in hours(pm10=200, no2=30)]
    saved = pd.concat([city_hours(), store.to_frame(more)])
    monkeypatch.setattr(open_meteo, "fetch", forecast)
    monkeypatch.setattr("nexora.live.history", lambda *a, **k: (saved, False))
    monkeypatch.setattr(predict_air, "_weather", lambda c: weather())
    monkeypatch.setattr(places, "_nominatim", lambda t, c: [places.Place("Here", "Here", 28.632, 77.219)])


def test_all_four_scenarios_with_a_place(full):
    c = cards(page("Delhi", "rain", "here"))
    assert c["Rain in 24 hours: today"] == "24.0 mm" and c["Rain in 24 hours: your scenario"] == "76.0 mm"
    row = flood.at("delhi", 28.632, 77.219)
    assert c["Score at Here: your scenario"] == str(row.score)
    c = cards(page("Delhi", "heat", "here"))
    assert c["Highest temperature: your scenario"] == "33 °C"
    c = cards(page("Delhi", "pollution", "here"))
    assert "Nearest station AQI: today" in c and c["City average AQI: today"] != c["City average AQI: your scenario"]
    c = cards(page("Delhi", "wind", "here"))
    before, after = (int(c[f"PM2.5 in about 24 hours: {k}"].split()[0]) for k in ("today", "your scenario"))
    assert after >= before


def test_zero_sliders_show_the_baseline(full):
    at = page("Delhi", "rain")
    for s in at.slider:
        s.set_value(0)
    at.run()
    c = cards(at)
    assert c["Rain in 24 hours: today"] == c["Rain in 24 hours: your scenario"]
    assert any(s.value.startswith("0 of") for s in at.subheader)


@pytest.mark.parametrize("city", [c.name for c in load_cities()])
@pytest.mark.parametrize("kind", ["rain", "heat", "pollution", "wind"])
def test_says_unavailable_when_data_is_missing(city, kind):
    assert "Unavailable" in page(city, kind).info[0].value


@pytest.mark.parametrize("text,kind,city,place,values", [
    ("100 mm rain in Bellandur for 6 hours", "rain", None, "Bellandur", {"hours": 6}),
    ("heavvy rain in bangalore koramangala", "rain", "bengaluru", "koramangala", {"hours": 24}),
    ("50% more rain", "rain", None, "", {"hours": 24, "percent": 50, "extra_mm": 0}),
    ("delhi pm2.5 up 40%", "pollution", "delhi", "", {"percent": 40}),
    ("3 C hotter in Fairlands salem for two days", "heat", "salem", "Fairlands", {"days": 2, "degrees": 3}),
    ("wind drops by half in delhi", "wind", "delhi", "", {"wind_percent": -50, "rain_mm": 0}),
    ("extra 30 mm rain over 12 hours in HSR Layout", "rain", None, "HSR Layout", {"hours": 12, "percent": 0, "extra_mm": 30}),
    ("tell me a joke", None, None, "", {})])
def test_reads_typed_scenarios(text, kind, city, place, values):
    t = typed.read(text)
    assert (t.kind, t.city, t.place, t.values) == (kind, city, place, values)
    assert typed.read(text) == t


def write(at, text):
    at.text_input(key="lab-text").set_value(text)
    at.button[0].click().run()
    assert not at.exception
    return at


def test_typing_sets_the_city_place_and_sliders(full):
    at = write(show("views/scenario.py", city="Salem"), "100 mm rain near Connaught Place delhi for 6 hours")
    assert at.title[0].value == "Delhi Scenario Lab" and "Understood" in at.success[0].value
    c = cards(at)
    assert c["Rain in 24 hours: your scenario"] == "118.0 mm" and "Score at Connaught Place: your scenario" in c
    at = write(at, "delhi reaches 40 degrees")
    assert cards(at)["Highest temperature: your scenario"] == "40 °C"
    at = write(at, "tell me a joke")
    assert "couldn't find" in at.warning[0].value


def test_typing_a_known_place_alone_finds_its_city(full):
    at = write(show("views/scenario.py", city="Delhi"), "rain 100mm koramangala")
    assert at.title[0].value == "Bengaluru Scenario Lab" and at.session_state["lab-place-bengaluru"] == "Koramangala"


def test_map_page_is_safe_and_complete():
    city = load_cities()[0]
    bad = [maps.point(12.9, 77.6, "</script><b>x", "", [], maps.pm_look(40))]
    page = maps.html(city, points=bad, shown=flood.areas(city.id)["score"], pins=maps.top_areas(city.id))
    assert page.count("</script>") == 1 and "__" not in page.replace("__proto__", "")
    data = json.loads(page.split("const D = ", 1)[1].split(", $ = id =>", 1)[0])
    assert len(data["areas"]) == len(flood.areas(city.id)) and len(data["pins"]) == 10 and data["marks"]


@pytest.mark.parametrize("city", [c.id for c in load_cities()])
def test_every_area_has_place_details(city):
    assert set(maps.places(city)["areas"]) == set(flood.areas(city)["cell"])
    top = maps.top_areas(city)
    assert len(top) == 10 and top["plain"].is_unique and top["score"].min() > 90
