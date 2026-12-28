"""Live road speeds from TomTom, for the owner's own computer only.

TomTom's terms (1 December 2026) shape this file. The free plan is for "internal evaluation and testing",
so the public app has no key and never shows this. Results may not be stored or shared between users
(clause 11.4), so nothing here is saved or cached: every press of the button asks again. Only the number
of requests made this month is written down, to stay inside the free 20,000.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock

import numpy as np

from nexora import http, roads
from nexora.config import City, data_dir

FLOW = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/12/json"
CREDIT = "https://api.tomtom.com/map/2/copyrights/caption.json"
LIMIT = 18_000   # stop well before the free 20,000 a month
_lock = Lock()


class TrafficError(Exception):
    """A message that is safe to show: it never holds the address, because that has the key in it."""


@dataclass
class Speed:
    road: str
    lat: float
    lon: float
    now: float
    usual: float
    closed: bool
    confidence: float
    path: list

    @property
    def share(self) -> float:
        return 0.0 if self.closed or not self.usual else self.now / self.usual


def key() -> str | None:
    return (os.getenv("TOMTOM_API_KEY") or "").strip() or None


def used() -> int:
    """Requests made this month from this computer."""
    path = data_dir() / "tomtom_requests.json"
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get(f"{datetime.now(timezone.utc):%Y-%m}", 0))
    except (OSError, ValueError, AttributeError):
        return 0


def _count(n: int) -> None:
    with _lock:
        path = data_dir() / "tomtom_requests.json"
        total = used() + n
        if total > LIMIT:
            raise TrafficError(f"This month's limit of {LIMIT:,} requests is used up. It starts again next month.")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({f"{datetime.now(timezone.utc):%Y-%m}": total}))


def _get(url: str, **params) -> dict:
    try:
        r = http.session.get(url, params={**params, "key": key()}, timeout=15)
    except Exception:   # the error text would show the key, so it is dropped
        raise TrafficError("TomTom did not answer. Check the internet connection.") from None
    if r.status_code in (401, 403):
        raise TrafficError("TomTom refused the key. Check TOMTOM_API_KEY in .env, then restart the app.")
    if r.status_code == 429:
        raise TrafficError("TomTom says there were too many requests. Try again in a minute.")
    if r.status_code != 200:
        raise TrafficError(f"TomTom answered with error {r.status_code}.")
    try:
        return r.json()
    except ValueError:
        raise TrafficError("TomTom's answer could not be read.") from None


def spots(city: City, most: int = 10) -> list[tuple[str, float, float]]:
    """The longest main roads within 12 km of the centre, each at its point nearest the centre, at least 1.2 km apart."""
    net, out = roads.network(city.id), []
    far = net.near(city.latitude, city.longitude)
    big = np.flatnonzero((net.kind <= 3) & ~net.link & (net.metres > 80) & (far < 12_000))
    total = np.bincount(net.name[big], net.metres[big], len(net.names))
    for i in np.argsort(-total):
        name = net.names[i]
        # Skip bare numbers such as NH44, and service roads.
        if not any(c.islower() for c in name) or "service" in name.lower():
            continue
        rows = big[net.name[big] == i]
        for e in rows[np.argsort(far[rows])][:40]:
            shape = net.shape(int(e))
            lat, lon = shape[len(shape) // 2] if len(shape) > 2 else shape.mean(axis=0)
            if all(roads.distance((lat, lon), o[1:]) > 1200 for o in out):
                out.append((name, float(lat), float(lon)))
                break
        if len(out) == most:
            break
    return out


def speeds(city: City) -> list[Speed]:
    places = spots(city)
    _count(len(places))

    def one(p):
        d = _get(FLOW, point=f"{p[1]:.5f},{p[2]:.5f}", unit="KMPH").get("flowSegmentData")
        if not d or not d.get("freeFlowSpeed"):
            return None
        path = [(c["latitude"], c["longitude"]) for c in d.get("coordinates", {}).get("coordinate", [])]
        return Speed(*p, float(d["currentSpeed"]), float(d["freeFlowSpeed"]), bool(d.get("roadClosure")),
                     float(d.get("confidence", 0)), path)
    with ThreadPoolExecutor(4) as pool:
        return [s for s in pool.map(one, places) if s]


def credit() -> str:
    """The copyright line TomTom asks for, from its own service."""
    return str(_get(CREDIT).get("copyrightsCaption") or "© TomTom")


def level(s: Speed) -> tuple[str, str, str]:
    """Words, dot colour and text colour. The cut-offs are ours, not TomTom's."""
    if s.closed:
        return "Closed", "#191919", "#ffffff"
    if s.share >= 0.8:
        return "Moving well", "#009a50", "#ffffff"
    if s.share >= 0.5:
        return "Slow", "#ff9900", "#191919"
    return "Very slow", "#b3261e", "#ffffff"
