"""Measured air quality from OpenAQ stations. Needs a free key in OPENAQ_API_KEY."""
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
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


def parse_hours(payload: dict, station: dict, parameter: dict, city, now: datetime) -> list:
    """Averages of whole hours. observed_at is the end of the hour."""
    records = []
    for r in payload.get("results", []):
        add(records, city_id=city.id, location_id=f"openaq-{station['id']}",
            location_name=station.get("name") or f"Station {station['id']}",
            latitude=station["coordinates"]["latitude"], longitude=station["coordinates"]["longitude"],
            metric=f"{parameter['name']}_1h", value=r["value"],
            unit=parameter["units"].replace("\u03bc", "\u00b5"),
            observed_at=datetime.fromisoformat(r["period"]["datetimeTo"]["utc"]), retrieved_at=now,
            source="openaq_hours", data_type=DataType.OBSERVED, coverage_note="Average of the hour")
    return records


class _Client:
    """Paced requests, and errors kept so one bad station does not stop the rest."""

    def __init__(self):
        self.headers = {"X-API-Key": openaq_key() or ""}
        self.errors, self.calls = [], 0
        self._turn, self._next = threading.Lock(), 0.0

    def get(self, path, params=None, timeout=10):
        """Several requests may be open at once, but they start PAUSE apart."""
        with self._turn:
            time.sleep(max(0.0, self._next - time.monotonic()))
            self._next = time.monotonic() + PAUSE
            self.calls += 1
        return get_json(URL + path, params, self.headers, timeout=timeout)

    def attempt(self, label, work) -> list:
        try:
            return work()
        except Exception as e:
            self.errors.append(f"{label}: {e}")
            return []

    def stations(self, city) -> list:
        return self.attempt(city.name, lambda: active_stations(
            self.get("/locations", {"bbox": bbox(city), "limit": 1000}), city, datetime.now(timezone.utc)))

    def finish(self, records) -> list:
        for e in self.errors[:20]:
            log.warning("OpenAQ %s", e)
        log.info("OpenAQ used %d requests, %d failed", self.calls, len(self.errors))
        if self.errors and not records:
            raise RuntimeError(self.errors[0])
        return records


def fetch(cities) -> list:
    """The newest reading of every sensor."""
    api, records = _Client(), []
    def one(job):
        city, s = job
        return api.attempt(f"{city.name} station {s['id']}", lambda: parse_latest(
            api.get(f"/locations/{s['id']}/latest", {"limit": 100}), s, city, datetime.now(timezone.utc)))

    jobs = [(c, s) for c in cities for s in api.stations(c)]
    with ThreadPoolExecutor(4) as pool:
        for found in pool.map(one, jobs):
            records += found
    return api.finish(records)


def fetch_hours(cities, hours: int = 30) -> list:
    """Hourly averages of the last 30 hours, so missed runs leave no gap."""
    api, records = _Client(), []
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def one(job):
        city, s, x = job
        return api.attempt(f"{city.name} sensor {x['id']}", lambda: parse_hours(
            api.get(f"/sensors/{x['id']}/hours", {"datetime_from": since, "limit": 100}),
            s, x["parameter"], city, datetime.now(timezone.utc)))

    jobs = [(c, s, x) for c in cities for s in api.stations(c) for x in s["sensors"]
            if x["parameter"]["name"] in WANTED]
    with ThreadPoolExecutor(4) as pool:
        for found in pool.map(one, jobs):
            records += found
    return api.finish(records)
