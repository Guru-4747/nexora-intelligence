"""Find a place inside a city, and what is known about conditions there.

Two kinds of answer, never mixed: a weather model's value at the point, and
measurements at the nearest air-quality stations with how far away they are.
"""
import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import pandas as pd
import yaml

from nexora import http, live, store
from nexora.config import ROOT
from nexora.sources import open_meteo
from nexora.sources.openaq import distance_km

NOMINATIM = "https://nominatim.openstreetmap.org/search"
PHOTON = "https://photon.komoot.io/api/"
MARGIN_KM = 40  # how far from the city centre a place may be
_turn = threading.Lock()


@dataclass(frozen=True)
class Place:
    name: str
    detail: str
    latitude: float
    longitude: float


@lru_cache
def known(city_id: str) -> dict[str, Place]:
    """Names to suggest while someone types: neighbourhoods first, then stations and hospitals."""
    data = json.loads((ROOT / f"maps/{city_id}_places.json").read_text(encoding="utf-8"))
    out = {n: Place(n, "Neighbourhood or locality, from OpenStreetMap", y, x) for n, y, x in data["names"]}
    for kind, word in (("station", "station"), ("hospital", "hospital or clinic")):
        for k, n, y, x in data["marks"]:
            if k == kind and len(n) > 2:
                label = n if word.split()[0] in n.lower() else f"{n} ({word})"
                out.setdefault(label, Place(n, f"{word.capitalize()}, from OpenStreetMap", y, x))
    first = {}
    for name, same in yaml.safe_load((ROOT / "config/names.yaml").read_text(encoding="utf-8"))[city_id].items():
        at = (same[0], same[1]) if isinstance(same, list) else (out[same].latitude, out[same].longitude)
        first[name] = Place(name, f"{name}, from OpenStreetMap", *at)
    return first | {k: v for k, v in out.items() if k not in first}


@lru_cache
def _lower(city_id: str) -> dict[str, Place]:
    out = {}
    for label, p in known(city_id).items():
        out.setdefault(label.lower(), p)
    return out


def _box(city) -> tuple[float, float, float, float]:
    d = MARGIN_KM / 111
    return city.longitude - d, city.latitude - d, city.longitude + d, city.latitude + d


def _nominatim(text: str, city) -> list[Place]:
    with _turn:  # their rule: at most one request a second
        time.sleep(1.1)
        rows = http.get_json(NOMINATIM, {"q": text, "format": "jsonv2", "limit": 8, "countrycodes": "in",
                                         "viewbox": ",".join(f"{v:.4f}" for v in _box(city)), "bounded": 1,
                                         "accept-language": "en"})
    return [Place(r.get("name") or r["display_name"].split(",")[0], r["display_name"],
                  float(r["lat"]), float(r["lon"])) for r in rows]


def _photon(text: str, city) -> list[Place]:
    rows = http.get_json(PHOTON, {"q": text, "limit": 8, "lat": city.latitude, "lon": city.longitude,
                                  "bbox": ",".join(f"{v:.4f}" for v in _box(city)), "lang": "en"})["features"]
    out = []
    for r in rows:
        p, (lon, lat) = r["properties"], r["geometry"]["coordinates"]
        parts = [p.get(k) for k in ("name", "street", "district", "city", "state", "postcode")]
        out.append(Place(p.get("name") or p.get("street") or text,
                         ", ".join(dict.fromkeys(x for x in parts if x)), lat, lon))
    return out


def from_coordinates(text: str) -> Place | None:
    m = re.fullmatch(r"\s*(-?\d{1,2}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*", text)
    if not m:
        return None
    lat, lon = float(m[1]), float(m[2])
    return Place(f"{lat:.4f}, {lon:.4f}", "Coordinates you entered", lat, lon)


def _near(places: list[Place], city) -> list[Place]:
    """Inside the margin, without repeats of the same name in the same spot."""
    kept = []
    for p in places:
        if distance_km(city.latitude, city.longitude, p.latitude, p.longitude) > MARGIN_KM:
            continue
        if any(k.name == p.name and distance_km(k.latitude, k.longitude, p.latitude, p.longitude) < 1
               for k in kept):
            continue
        kept.append(p)
    return kept[:5]


def search(text: str, city) -> tuple[list[Place], bool]:
    """(places inside this city's area, whether the search service failed)"""
    text = " ".join(text.split())[:100]
    point = from_coordinates(text)
    if point:
        return _near([point], city), False
    if text.lower() in _lower(city.id):   # one of our own suggestions, so no need to ask anyone
        return [_lower(city.id)[text.lower()]], False
    if len(text) >= 3:   # a half-typed name means our first suggestions, not a far-off match for those letters
        begun = [p for k, p in _lower(city.id).items() if k.startswith(text.lower())]
        if begun:
            return begun[:5], False

    def ask():
        try:
            found = _nominatim(text, city)
        except Exception:
            found = []
        return _near(found, city) or _near(_photon(text, city), city)
    found, failed = live.cached(f"place:{city.id}:{text.lower()}", timedelta(days=1), ask)
    return found or [], failed


def weather_at(place: Place, city) -> tuple[pd.DataFrame, bool]:
    """Model values at the point. Not saved: the history holds fixed places only."""
    lat, lon = round(place.latitude, 3), round(place.longitude, 3)
    spot = city.model_copy(update={"id": f"{city.id}-place", "latitude": lat, "longitude": lon})
    df, failed = live.cached(f"point:{lat}:{lon}", timedelta(minutes=15),
                             lambda: store.to_frame(open_meteo.fetch([spot])))
    if df is None:
        return pd.DataFrame(columns=store.COLUMNS), failed
    return df[(df["data_type"] == "model_estimate")
              | (df["observed_at"] > pd.Timestamp(datetime.now(timezone.utc)))], failed


def nearest(stations: pd.DataFrame, place: Place) -> pd.DataFrame:
    """Station rows with a km column, nearest first."""
    km = [distance_km(place.latitude, place.longitude, a, b)
          for a, b in zip(stations["latitude"], stations["longitude"])]
    return stations.assign(km=km).sort_values("km")
