"""Measured airport weather from the Aviation Weather Center. No key needed."""
import math
from datetime import datetime, timezone

from nexora.http import get_json
from nexora.schema import DataType
from nexora.sources import add

URL = "https://aviationweather.gov/api/data/metar"
KNOT_TO_KMH = 1.852


def humidity(temp: float, dew: float) -> float:
    """Relative humidity from temperature and dew point (Magnus formula)."""
    def vapour(t):
        return math.exp(17.625 * t / (243.04 + t))
    return round(min(100.0, 100 * vapour(dew) / vapour(temp)), 1)


def is_raining(weather: str | None) -> int:
    """1 if rain or drizzle is falling at the airport itself.

    VC means "nearby" and RE means "recently", so neither counts."""
    codes = (weather or "").upper().split()
    return int(any(("RA" in c or "DZ" in c) and not c.startswith(("VC", "RE")) for c in codes))


def parse(payload: list, cities, now: datetime) -> list:
    by_airport = {c.airport: c for c in cities}
    records = []
    for m in payload:
        city = by_airport.get(m.get("icaoId"))
        if city is None or not m.get("obsTime"):
            continue
        base = dict(
            city_id=city.id, location_id=city.airport, location_name=city.airport_name,
            latitude=m.get("lat", city.latitude), longitude=m.get("lon", city.longitude),
            observed_at=datetime.fromtimestamp(m["obsTime"], timezone.utc), retrieved_at=now,
            source="metar", data_type=DataType.OBSERVED, coverage_note="At the airport only")
        temp, dew, wind = m.get("temp"), m.get("dewp"), m.get("wspd")
        add(records, **base, metric="temperature", value=temp, unit="°C")
        add(records, **base, metric="dew_point", value=dew, unit="°C")
        add(records, **base, metric="pressure", value=m.get("altim"), unit="hPa")
        add(records, **base, metric="wind_speed", unit="km/h",
            value=None if wind is None else round(wind * KNOT_TO_KMH, 1))
        add(records, **base, metric="rain_reported", value=is_raining(m.get("wxString")), unit="yes/no")
        if temp is not None and dew is not None:
            add(records, **{**base, "coverage_note": "At the airport only; calculated from dew point"},
                metric="humidity", value=humidity(temp, dew), unit="%")
    return records


def fetch(cities, hours: int = 3) -> list:
    # Three hours by default, so one late or missed run leaves no gap.
    payload = get_json(URL, {"ids": ",".join(c.airport for c in cities), "format": "json", "hours": hours})
    records = parse(payload, cities, datetime.now(timezone.utc))
    if not records:
        raise RuntimeError("METAR returned no usable reports")
    return records
