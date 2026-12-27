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
