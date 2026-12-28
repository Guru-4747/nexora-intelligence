"""The ML features and pages, and place search."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from nexora import places, store
from nexora.config import load_cities
from nexora.ml import features as F
from nexora.ml import predict
from nexora.sources import open_meteo
from tests.test_app import ago, cards, choose, pm, rec, show

NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)


def history(hours=24 * 12, ahead=24):
    t = pd.date_range(NOW - timedelta(hours=hours), NOW + timedelta(hours=ahead), freq="h")
    warm = 25 + 5 * np.sin(2 * np.pi * t.hour / 24)
    fc = pd.DataFrame({"time": t, "temperature_2m": warm + 2, "relative_humidity_2m": 50.0,
                       "wind_speed_10m": 8.0, "cloud_cover": 10.0, "pressure_msl": 1010.0, "precipitation": 0.0})
    past = t <= NOW
    return fc, pd.DataFrame({"valid": t[past], "temp": warm[past], "rain": 0})


def test_features_never_use_measurements_newer_than_25_hours():
    fc, obs = history()
    a = F.build(fc, obs, "delhi")
    changed = obs.copy()
    changed.loc[changed["valid"] > NOW - timedelta(hours=F.LEAD), ["temp", "rain"]] = [99, 1]
    b = F.build(fc, changed, "delhi")
    pd.testing.assert_series_equal(a.loc[NOW, F.FEATURES], b.loc[NOW, F.FEATURES])
    changed.loc[changed["valid"] == NOW - timedelta(hours=F.LEAD), "temp"] = 99
    assert F.build(fc, changed, "delhi").loc[NOW, "err_latest"] != a.loc[NOW, "err_latest"]


def test_observation_must_be_close_to_the_hour():
    t = pd.Timestamp("2026-06-01 10:00", tz="UTC")
    obs = pd.DataFrame({"valid": [t + pd.Timedelta(minutes=30), t + pd.Timedelta(minutes=58)],
                        "temp": [20, 21], "rain": [1, 0]})
    out = F.hourly_observations(obs)
    assert out["temp"].dropna().to_dict() == {t + pd.Timedelta(hours=1): 21}
    assert out.loc[t + pd.Timedelta(hours=1), "rain"] == 1


def test_saved_model_corrects_a_steady_error():
    fc, obs = history()
    out = predict.run(fc, obs, "bengaluru", NOW)
    s = out.scored
    assert len(out.ahead) == 24 and len(s) > 100
    assert (s["model"] - s["temp"]).abs().mean() < (s["fc_temp"] - s["temp"]).abs().mean()
    assert out.hours["rain_p"].between(0, 1).all()


def test_model_beat_every_simple_method_in_the_recorded_test():
    e = predict.info()["temperature"]["all"]
    assert e["model"]["mae"] < min(e[k]["mae"] for k in ("raw", "yesterday", "recent_bias"))


def test_model_page(monkeypatch):
    fc, obs = history()
    monkeypatch.setattr(predict, "_reports", lambda c: (obs, 13.2, 77.7))
    monkeypatch.setattr(predict, "_forecast", lambda lat, lon: fc)
    at = show("views/model.py")
    assert "Model: average miss" in cards(at) and not at.warning


def test_model_page_offline_still_shows_the_test():
    at = show("views/model.py")
    assert at.warning and [s.value for s in at.subheader] == ["The full test"]


@pytest.mark.parametrize("text,ok", [("12.93, 77.62", True), ("12.93 77.62", True), ("Koramangala", False),
                                     ("560034", False)])
def test_coordinates(text, ok):
    assert (places.from_coordinates(text) is not None) == ok


def test_search_falls_back_and_keeps_only_places_in_the_city(monkeypatch):
    here, far = places.Place("A", "A", 12.95, 77.6), places.Place("A", "A", 28.6, 77.2)
    def broken(*a):
        raise RuntimeError("blocked")
    monkeypatch.setattr(places, "_nominatim", broken)
    monkeypatch.setattr(places, "_photon", lambda t, c: [far, here, here])
    assert places.search("A", load_cities()[0]) == ([here], False)


def test_place_page(monkeypatch):
    place = places.Place("Koramangala", "Koramangala, Bengaluru", 12.935, 77.624)
    monkeypatch.setattr(places, "_nominatim", lambda t, c: [place])
    now = [rec(source="open_meteo", data_type="model_estimate", metric="temperature", value=28.4)]
    monkeypatch.setattr(open_meteo, "fetch", lambda cities: now)
    store.save([pm("Near", 40, latitude=12.94, longitude=77.62), pm("Far", 90, latitude=13.1, longitude=77.6),
                pm("Nearest but old", 5, latitude=12.935, longitude=77.624, t=ago(hours=30))])
    at = show("views/place.py")
    assert not at.header
    choose(at, next(b.key for b in at.selectbox if b.key.startswith("text-")), "near my office")
    at.button[0].click().run()
    assert not at.exception and at.header[0].value == "Koramangala"
    assert cards(at)["Temperature"] == "28.4 °C" and cards(at)["PM2.5"] == "40 µg/m³"
    assert any("0.7 km away" in c.value for c in at.caption)
    assert at.dataframe[0].value["Station"].tolist() == ["Near", "Far"]
    assert "Nearest" not in store.load()["location_name"].tolist()


def test_place_page_shows_everything(monkeypatch):
    from nexora.ml import predict_air
    from tests.test_air import END, city_hours, weather
    place = places.Place("Connaught Place", "Connaught Place, New Delhi", 28.632, 77.219)
    monkeypatch.setattr(places, "_nominatim", lambda t, c: [place])
    ahead = [rec(city_id="delhi-place", source="open_meteo", data_type="forecast", metric=m, unit=u, value=v,
                 observed_at=ago(hours=-h)) for h in range(1, 40)
             for m, u, v in (("temperature", "°C", 20 + h % 5), ("wind_speed", "km/h", 9), ("precipitation_1h", "mm", 0.5))]
    monkeypatch.setattr(open_meteo, "fetch", lambda cities: ahead)
    more = [rec(city_id="delhi", source="openaq_hours", location_id="S0", location_name="S0", metric=m, value=v,
                unit="µg/m³", latitude=28.6, longitude=77.2, observed_at=END - timedelta(hours=h), retrieved_at=END)
            for m, v in (("pm10_1h", 200), ("no2_1h", 30)) for h in range(2, 26)]
    saved = pd.concat([city_hours(), store.to_frame(more)])
    monkeypatch.setattr("nexora.live.history", lambda *a, **k: (saved, False))
    monkeypatch.setattr(predict_air, "_weather", lambda c: weather())
    fc, obs = history()
    monkeypatch.setattr(predict, "_reports", lambda c: (obs, 28.56, 77.1))
    monkeypatch.setattr(predict, "_forecast", lambda lat, lon: fc)
    at = show("views/place.py", city="Delhi")
    choose(at, next(b.key for b in at.selectbox if b.key.startswith("text-")), "connaught place")
    at.button[0].click().run()
    assert not at.exception
    c = cards(at)
    assert c["Warmest"] == "24 °C" and c["Total rain"] == "12.0 mm" and "Poor" in c["AQI, last 24 hours"]
    assert "µg/m³" in c["PM2.5 in about 24 hours"] and "°C" in c["Warmest at the airport"]
    assert any("out of 100" in m.value and "Experimental" in m.value for m in at.markdown)


@pytest.mark.parametrize("city", [c.name for c in load_cities()])
def test_place_page_offline_in_every_city(monkeypatch, city):
    c = next(c for c in load_cities() if c.name == city)
    monkeypatch.setattr(places, "_nominatim", lambda t, x: [places.Place("Centre", "Centre", c.latitude, c.longitude)])
    at = show("views/place.py", city=city)
    choose(at, next(b.key for b in at.selectbox if b.key.startswith("text-")), "centre")
    at.button[0].click().run()
    assert not at.exception and cards(at)["AQI, last 24 hours"] == "No data"
    assert any("out of 100" in m.value for m in at.markdown)


def test_place_weather_falls_back_to_the_city_centre_and_says_so(monkeypatch):
    monkeypatch.setattr(places, "_nominatim", lambda t, c: [places.Place("Here", "Here", 12.935, 77.624)])
    saved = [rec(source="open_meteo", data_type="forecast", location_id="c", metric=m, unit=u, value=v,
                 observed_at=ago(hours=-h), retrieved_at=ago(hours=1)) for h in range(1, 40)
             for m, u, v in (("temperature", "°C", 23), ("wind_speed", "km/h", 9), ("precipitation_1h", "mm", 0))]
    store.save([*saved, rec(source="open_meteo", data_type="model_estimate", location_id="c", metric="temperature",
                            value=21.5, observed_at=ago(hours=1), retrieved_at=ago(hours=1))])
    at = show("views/place.py")
    choose(at, next(b.key for b in at.selectbox if b.key.startswith("text-")), "here")
    at.button[0].click().run()
    assert not at.exception and "Bengaluru centre" in at.warning[0].value
    assert cards(at)["Temperature"] == "21.5 °C" and cards(at)["Warmest"] == "23 °C"
    assert "Weather at Bengaluru centre" in [s.value for s in at.subheader]


def test_place_not_found(monkeypatch):
    monkeypatch.setattr(places, "_nominatim", lambda t, c: [])
    monkeypatch.setattr(places, "_photon", lambda t, c: [])
    at = show("views/place.py")
    choose(at, next(b.key for b in at.selectbox if b.key.startswith("text-")), "qwerty")
    at.button[0].click().run()
    assert "Nothing called" in at.info[0].value
