"""Measured air quality from OpenAQ stations. Needs a free key in OPENAQ_API_KEY."""
import logging
import math
import time
from datetime import datetime, timedelta, timezone

from nexora.config import openaq_key
from nexora.http import get_json
from nexora.schema import DataType
from nexora.sources import add

log = logging.getLogger("nexora")
URL = "https://api.openaq.org/v3"
PAUSE = 1.1         # the free limit is 60 requests a minute
MAX_STATIONS = 40   # per city, nearest first
WANTED = {"pm25", "pm10", "no2"}


def distance_km(lat1, lon1, lat2, lon2) -> float:
    a, b = math.radians(lat1), math.radians(lat2)
    h = (math.sin((b - a) / 2) ** 2
         + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def bbox(city) -> str:
    """min longitude, min latitude, max longitude, max latitude"""
    dy = city.search_radius_km / 111.32
    dx = dy / math.cos(math.radians(city.latitude))
    return ",".join(f"{v:.4f}" for v in (city.longitude - dx, city.latitude - dy,
                                         city.longitude + dx, city.latitude + dy))


def active_stations(payload: dict, city, now: datetime) -> list:
    """Fixed stations inside the radius that reported in the last 48 hours."""
    found = []
    for s in payload.get("results", []):
        last = (s.get("datetimeLast") or {}).get("utc")
        if s.get("isMobile") or not last:
            continue
        if now - datetime.fromisoformat(last) > timedelta(hours=48):
            continue
        if not any(x["parameter"]["name"] in WANTED for x in s.get("sensors", [])):
            continue
        xy = s["coordinates"]
        km = distance_km(city.latitude, city.longitude, xy["latitude"], xy["longitude"])
        if km <= city.search_radius_km:
            found.append((km, s))
    found.sort(key=lambda f: f[0])
    return [s for _, s in found[:MAX_STATIONS]]


def parse_latest(payload: dict, station: dict, city, now: datetime) -> list:
    sensors = {x["id"]: x["parameter"] for x in station["sensors"]}
    records = []
    for r in payload.get("results", []):
        p = sensors.get(r["sensorsId"])
        if p is None or p["name"] not in WANTED:
            continue
        when = datetime.fromisoformat(r["datetime"]["utc"])
        if now - when > timedelta(hours=48):
            continue  # this sensor has stopped, even if the station has not
        add(records, city_id=city.id, location_id=f"openaq-{station['id']}",
            location_name=station.get("name") or f"Station {station['id']}",
            latitude=station["coordinates"]["latitude"], longitude=station["coordinates"]["longitude"],
            metric=p["name"], value=r["value"], unit=p["units"].replace("\u03bc", "\u00b5"),
            observed_at=when, retrieved_at=now, source="openaq", data_type=DataType.OBSERVED,
            coverage_note="At this station" + ("" if station.get("isMonitor") else "; low-cost sensor"))
    return records


def fetch(cities) -> list:
    headers = {"X-API-Key": openaq_key() or ""}
    records, errors, calls = [], [], 0

    def get(path, params=None):
        nonlocal calls
        calls += 1
        time.sleep(PAUSE)
        return get_json(URL + path, params, headers)

    for city in cities:
        try:
            now = datetime.now(timezone.utc)
            stations = active_stations(get("/locations", {"bbox": bbox(city), "limit": 1000}), city, now)
        except Exception as e:
            errors.append(f"{city.name}: {e}")
            continue
        for s in stations:
            try:
                records += parse_latest(get(f"/locations/{s['id']}/latest", {"limit": 100}),
                                        s, city, datetime.now(timezone.utc))
            except Exception as e:
                errors.append(f"{city.name} station {s['id']}: {e}")
    for e in errors:
        log.warning("OpenAQ %s", e)
    if errors and not records:
        raise RuntimeError(errors[0])
    log.info("OpenAQ used %d requests", calls)
    return records
