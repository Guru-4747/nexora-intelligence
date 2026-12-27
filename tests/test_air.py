"""AQI rules and hourly averages."""
from datetime import timedelta

import pandas as pd
import pytest

from nexora import aqi, store
from nexora.config import load_cities
from nexora.sources import openaq
from tests.test_core import rec

END = pd.Timestamp.now("UTC").floor("h")


def hours(n=24, station="A", **levels):
    return [rec(source="openaq_hours", location_id=station, location_name=station, metric=f"{p}_1h",
                value=v, unit="µg/m³", observed_at=END - timedelta(hours=h), retrieved_at=END)
            for p, v in levels.items() for h in range(n)]


@pytest.mark.parametrize("pollutant,average,index", [
    ("pm25", 0, 0), ("pm25", 30, 50), ("pm25", 60, 100), ("pm25", 75, 150), ("pm25", 120, 300),
    ("pm25", 250, 400), ("pm25", 999, 500), ("pm10", 100, 100), ("pm10", 250, 200), ("pm10", 430, 400),
    ("no2", 40, 50), ("no2", 180, 200), ("no2", 400, 400)])
def test_breakpoints(pollutant, average, index):
    assert aqi.sub_index(pollutant, average) == pytest.approx(index)


def test_worst_pollutant_sets_the_aqi():
    s = aqi.stations(store.to_frame(hours(pm25=75, pm10=80, no2=20)), END).iloc[0]
    assert (s["aqi"], s["main"], s["category"]) == (150, "pm25", "Moderate")


def test_too_few_hours_or_pollutants_gives_no_aqi():
    for bad in (hours(15, pm25=75, pm10=80, no2=20), hours(pm25=75, pm10=80)):
        assert aqi.stations(store.to_frame(bad), END)["aqi"].isna().all()


def test_old_station_is_left_out():
    df = store.to_frame(hours(pm25=75, pm10=80, no2=20))
    assert aqi.stations(df, END + timedelta(hours=7)).empty


def test_hour_ends_at_datetime_to(now):
    s = {"id": 1, "name": "S", "coordinates": {"latitude": 12.9, "longitude": 77.6}}
    payload = {"results": [{"value": 40.5, "period": {"datetimeTo": {"utc": "2026-12-27T09:00:00Z"}}}]}
    r = openaq.parse_hours(payload, s, {"name": "pm25", "units": "µg/m³"}, load_cities()[0], now)[0]
    assert (r.metric, r.value, r.observed_at.hour) == ("pm25_1h", 40.5, 9)


def city_hours(n=60, spike=None):
    """Six stations with a daily cycle, ending two hours ago."""
    import numpy as np
    out = []
    for k in range(6):
        for h in range(n):
            t = END - timedelta(hours=h + 2)
            v = 100 + 10 * k + 30 * np.sin(2 * np.pi * t.hour / 24)
            if spike and k == 0 and h == 0:
                v *= spike
            out.append(rec(city_id="delhi", source="openaq_hours", location_id=f"S{k}", location_name=f"S{k}",
                           latitude=28.6 + k / 100, longitude=77.2, metric="pm25_1h", value=v, unit="µg/m³",
                           observed_at=t, retrieved_at=END))
    return store.to_frame(out)


def weather():
    t = pd.date_range(END - timedelta(hours=72), END + timedelta(hours=48), freq="h")
    return pd.DataFrame({"time": t, "temperature_2m": 18.0, "relative_humidity_2m": 70.0, "wind_speed_10m": 6.0,
                         "wind_direction_10m": 300.0, "cloud_cover": 10.0, "pressure_msl": 1016.0, "precipitation": 0.0})


def test_features_use_nothing_after_the_newest_reading():
    from nexora.ml import air_features as F
    g = F.grid(city_hours().rename(columns={"observed_at": "time", "location_id": "station", "value": "pm25"}))
    where = pd.DataFrame({"latitude": 28.6, "longitude": 77.2}, index=g.columns)
    t0, changed = g.index[40], g.copy()
    changed.loc[changed.index > t0] = 500

    def pick(x, h):
        d = F.build(x, weather(), where, h)
        return d.loc[d["t0"] == t0, F.FEATURES].reset_index(drop=True)
    for h in F.HORIZONS:
        pd.testing.assert_frame_equal(pick(g, h), pick(changed, h))


def test_live_forecast_covers_every_station():
    from nexora.ml import predict_air
    fc = predict_air.forecast(city_hours(), weather(), END, "delhi")
    assert len(fc) == 12 and (fc["time"] > END).all() and fc["best"].between(20, 400).all()


def test_only_a_sudden_local_change_is_unusual():
    from nexora.ml import predict_air
    assert predict_air.unusual(city_hours()).empty
    assert predict_air.unusual(city_hours(spike=5))["station"].tolist() == ["S0"]


def test_each_city_shows_the_method_that_did_best_in_its_test():
    from nexora.config import load_cities
    from nexora.ml import predict_air
    have = {c.id: predict_air.info(c.id) for c in load_cities()}
    assert have["delhi"] and have["salem"] is None
    for city, meta in have.items():
        for h, t in (meta["test"] if meta else {}).items():
            scores = {k: t[k]["mae"] for k in ("latest", "yesterday", "day_mean", "model")}
            assert scores[meta["use"][h]] == min(scores.values()) and meta["city"] == city


def test_air_page(monkeypatch):
    from nexora.ml import predict_air
    from tests.test_app import cards, show
    more = [rec(city_id="delhi", source="openaq_hours", location_id="S0", location_name="S0", metric=m, value=v,
                unit="µg/m³", observed_at=END - timedelta(hours=h), retrieved_at=END)
            for m, v in (("pm10_1h", 200), ("no2_1h", 30)) for h in range(2, 26)]
    df = pd.concat([city_hours(), store.to_frame(more)])
    monkeypatch.setattr("nexora.live.history", lambda *a, **k: (df, False))
    monkeypatch.setattr(predict_air, "_weather", lambda c: weather())
    at = show("views/air.py", city="Delhi")
    assert "Poor" in cards(at)["City average"] and "In about 6 hours" in cards(at)
    assert "Only 6 of 40 stations" in at.warning[0].value


def test_air_page_without_stations():
    from tests.test_app import show
    assert "no OpenAQ station" in show("views/air.py", city="Salem").info[0].value
