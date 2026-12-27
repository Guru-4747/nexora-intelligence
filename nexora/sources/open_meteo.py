"""Model weather from Open-Meteo. No key needed (non-commercial use, CC BY 4.0).

These are model values. "Now" is saved as model_estimate, never as observed.
"""
from datetime import datetime, timedelta, timezone

from nexora.http import get_json
from nexora.schema import DataType
from nexora.sources import add

URL = "https://api.open-meteo.com/v1/forecast"
HOURS_AHEAD = 72
NOTE = "Model value for the city centre, not a measurement"

# Open-Meteo name: (our metric, our unit, unit Open-Meteo should report)
CURRENT = {
    "temperature_2m": ("temperature", "°C", "°C"),
    "relative_humidity_2m": ("humidity", "%", "%"),
    "wind_speed_10m": ("wind_speed", "km/h", "km/h"),
    "pressure_msl": ("pressure", "hPa", "hPa"),
    "precipitation": ("precipitation_15min", "mm", "mm"),
}
HOURLY = {
    "temperature_2m": ("temperature", "°C", "°C"),
    "relative_humidity_2m": ("humidity", "%", "%"),
    "wind_speed_10m": ("wind_speed", "km/h", "km/h"),
    "precipitation": ("precipitation_1h", "mm", "mm"),  # total for the hour before
}


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def _check_units(reported: dict, expected: dict) -> None:
    for name, (_, _, unit) in expected.items():
        if reported.get(name) != unit:
            raise RuntimeError(f"Open-Meteo sent {name} in {reported.get(name)!r}, expected {unit!r}")


def parse(payload, cities, now: datetime) -> list:
    places = payload if isinstance(payload, list) else [payload]
    if len(places) != len(cities):
        raise RuntimeError(f"Open-Meteo returned {len(places)} places for {len(cities)} cities")
    records = []
    for city, p in zip(cities, places):
        base = dict(
            city_id=city.id, location_id=f"{city.id}-centre", location_name=f"{city.name} centre",
            latitude=city.latitude, longitude=city.longitude, retrieved_at=now,
            source="open_meteo", model_version="open-meteo best_match", coverage_note=NOTE)

        current = p["current"]
        _check_units(p["current_units"], CURRENT)
        for name, (metric, unit, _) in CURRENT.items():
            if name == "precipitation" and current.get("interval") != 900:
                continue  # the total would not cover 15 minutes
            add(records, **base, metric=metric, unit=unit, value=current.get(name),
                observed_at=_utc(current["time"]), data_type=DataType.MODEL_ESTIMATE)

        hourly = p["hourly"]
        _check_units(p["hourly_units"], HOURLY)
        for i, t in enumerate(hourly["time"]):
            when = _utc(t)
            if not now < when <= now + timedelta(hours=HOURS_AHEAD):
                continue
            for name, (metric, unit, _) in HOURLY.items():
                add(records, **base, metric=metric, unit=unit, value=hourly[name][i],
                    observed_at=when, data_type=DataType.FORECAST)
    return records


def fetch(cities) -> list:
    payload = get_json(URL, {
        "latitude": ",".join(str(c.latitude) for c in cities),
        "longitude": ",".join(str(c.longitude) for c in cities),
        "current": ",".join(CURRENT), "hourly": ",".join(HOURLY),
        "forecast_days": 4, "timezone": "UTC"})
    return parse(payload, cities, datetime.now(timezone.utc))
