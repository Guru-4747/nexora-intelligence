import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from nexora.schema import DataType
from nexora.sources import metar, open_meteo, openaq

FIX = Path(__file__).parent / "fixtures"


def pick(records, metric, place):
    return next(r for r in records if r.metric == metric and place in (r.city_id, r.location_id))


def test_metar_reads_real_report(cities, now):
    recs = metar.parse(json.loads((FIX / "metar.json").read_text(encoding="utf-8")), cities, now)
    t = pick(recs, "temperature", "bengaluru")
    assert (t.value, t.unit, t.data_type) == (26, "°C", DataType.OBSERVED)
    assert t.observed_at.isoformat() == "2026-12-27T09:00:00+00:00"
    assert pick(recs, "wind_speed", "salem").value == 3.7   # 2 knots
    assert 38 < pick(recs, "humidity", "bengaluru").value < 40


def test_metar_skips_missing_values_and_unknown_airports(cities, now):
    recs = metar.parse([{"icaoId": "KJFK", "obsTime": 1798362000, "temp": 1},
                        {"icaoId": "VOMM", "obsTime": 1798362000, "temp": None}], cities, now)
    assert [r.metric for r in recs] == ["rain_reported"]


@pytest.mark.parametrize("wx,expected", [
    (None, 0), ("HZ", 0), ("-RA", 1), ("+TSRA BR", 1), ("DZ", 1), ("SHRA", 1),
    ("TS", 0), ("VCSH", 0), ("RERA", 0), ("VCTS -RA", 1)])
def test_rain_codes(wx, expected):
    assert metar.is_raining(wx) == expected


def place(now, temp=26.1):
    start = now.replace(hour=0, minute=0)
    times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(96)]
    return {
        "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "km/h",
                          "pressure_msl": "hPa", "precipitation": "mm"},
        "current": {"time": "2026-12-27T09:15", "interval": 900, "temperature_2m": temp,
                    "relative_humidity_2m": 40, "wind_speed_10m": 9.4, "pressure_msl": 1016.2,
                    "precipitation": 0.0},
        "hourly_units": {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "km/h",
                         "precipitation": "mm"},
        "hourly": {"time": times, "temperature_2m": [20.0] * 96, "relative_humidity_2m": [50] * 96,
                   "wind_speed_10m": [5.0] * 96, "precipitation": [0.0] * 96}}


def test_open_meteo_now_is_never_called_observed(cities, now):
    recs = open_meteo.parse([place(now, 20 + i) for i in range(6)], cities, now)
    assert {r.data_type for r in recs} == {DataType.MODEL_ESTIMATE, DataType.FORECAST}
    fc = [r for r in recs if r.data_type == DataType.FORECAST]
    assert len(fc) == 6 * 72 * 4 and all(r.observed_at > now for r in fc)
    est = [r for r in recs if r.data_type == DataType.MODEL_ESTIMATE and r.metric == "temperature"]
    assert [r.value for r in est] == [20, 21, 22, 23, 24, 25]   # city order kept


def test_open_meteo_stops_on_changed_units(cities, now):
    p = place(now)
    p["current_units"]["temperature_2m"] = "°F"
    with pytest.raises(RuntimeError, match="expected"):
        open_meteo.parse([p] * 6, cities, now)


def station(id=1, lat=12.98, lon=77.60, last="2026-12-27T09:00:00Z", **extra):
    return {"id": id, "name": f"S{id}", "isMobile": False, "isMonitor": True,
            "coordinates": {"latitude": lat, "longitude": lon}, "datetimeLast": {"utc": last},
            "sensors": [{"id": 10, "parameter": {"name": "pm25", "units": "µg/m³"}},
                        {"id": 11, "parameter": {"name": "o3", "units": "µg/m³"}}], **extra}


def reading(value, sensor=10, utc="2026-12-27T09:00:00Z"):
    return {"sensorsId": sensor, "value": value, "datetime": {"utc": utc}}


def test_openaq_keeps_only_near_active_fixed_stations(cities, now):
    payload = {"results": [station(1), station(2, last="2024-01-01T00:00:00Z"), station(3, lat=13.6),
                           station(4, isMobile=True), {**station(5), "datetimeLast": None}]}
    assert [s["id"] for s in openaq.active_stations(payload, cities[0], now)] == [1]


def test_openaq_values(cities, now):
    rows = {"results": [reading(42), reading(-999), reading(985), reading(5, sensor=11),
                        reading(30, utc="2024-01-01T00:00:00Z")]}
    recs = openaq.parse_latest(rows, station(), cities[0], now)
    assert [(r.value, r.quality_flag) for r in recs] == [(42, "ok"), (985, "suspect")]


def test_openaq_bbox_is_longitude_first(cities):
    west, south, east, north = map(float, openaq.bbox(cities[0]).split(","))
    assert west < 77.5946 < east and south < 12.9716 < north


# Real answers, saved by scripts/save_responses.py on 28 December 2026 ----------------------------------------------

def saved(name):
    d = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    return d["answer"], datetime.fromisoformat(d["saved_at"])


def test_real_open_meteo_answer(cities):
    answer, when = saved("open_meteo")
    recs = open_meteo.parse(answer, cities, when)
    assert {r.city_id for r in recs} == {c.id for c in cities}
    now_values = [r for r in recs if r.data_type == DataType.MODEL_ESTIMATE]
    assert len(now_values) == 6 * 5 and all(when - r.observed_at < timedelta(hours=1) for r in now_values)
    assert answer[4]["current"]["temperature_2m"] == pick(now_values, "temperature", "delhi").value


def test_real_openaq_answers(cities):
    delhi = next(c for c in cities if c.id == "delhi")
    places, when = saved("openaq_locations")
    stations = openaq.active_stations(places, delhi, when)
    assert stations and all(s["id"] in {x["id"] for x in places["results"]} for s in stations)
    latest = openaq.parse_latest(saved("openaq_latest")[0], stations[0], delhi, when)
    assert {r.metric for r in latest} == {"pm25", "pm10", "no2"} and {r.unit for r in latest} == {"µg/m³"}
    pm = next(x["parameter"] for x in stations[0]["sensors"] if x["parameter"]["name"] == "pm25")
    answer, _ = saved("openaq_hours")
    hours = openaq.parse_hours(answer, stations[0], pm, delhi, when)
    assert len(hours) == len(answer["results"]) and {r.metric for r in hours} == {"pm25_1h"}
    assert hours[-1].observed_at.isoformat() == answer["results"][-1]["period"]["datetimeTo"]["utc"].replace("Z", "+00:00")
