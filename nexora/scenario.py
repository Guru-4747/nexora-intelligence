"""Scenario Lab calculations. No page code, no clock, no randomness.

The same inputs always give the same result, and no change gives exactly the baseline,
because both go through the same formulas.
"""
from functools import lru_cache

import numpy as np
import pandas as pd
import yaml

from nexora import aqi
from nexora.config import ROOT

BANDS = ["0-20", "21-40", "41-60", "61-80", "81-100"]
# US National Weather Service levels, in °F
HEAT = [(80, "Below caution"), (90, "Caution"), (103, "Extreme caution"), (125, "Danger"), (999, "Extreme danger")]
HEAT_LIMIT = (110 - 32) / 1.8  # the published heat index chart stops at 110 °F


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "config/scenarios.yaml").read_text(encoding="utf-8"))


def rain_hours(hourly: pd.Series, now: pd.Timestamp, percent: float, extra_mm: float, hours: int) -> pd.Series:
    """Rain by the hour for 24 hours, after changing the first `hours` of it. hourly: mm by time."""
    day = hourly[(hourly.index > now) & (hourly.index <= now + pd.Timedelta(hours=24))]
    first = day.index <= now + pd.Timedelta(hours=hours)
    return day * np.where(first, 1 + percent / 100, 1.0) + np.where(first, extra_mm / max(first.sum(), 1), 0.0)


def bands(score: pd.Series) -> pd.Series:
    return pd.cut(score, [-1, 20, 40, 60, 80, 100], labels=BANDS)


def heat_index(celsius, humidity) -> np.ndarray:
    """US National Weather Service heat index, in °C."""
    t, rh = np.asarray(celsius, float) * 1.8 + 32, np.asarray(humidity, float)
    simple = (0.5 * (t + 61 + (t - 68) * 1.2 + rh * 0.094) + t) / 2
    full = (-42.379 + 2.04901523 * t + 10.14333127 * rh - 0.22475541 * t * rh - 0.00683783 * t**2
            - 0.05481717 * rh**2 + 0.00122874 * t**2 * rh + 0.00085282 * t * rh**2 - 0.00000199 * t**2 * rh**2)
    dry = (13 - rh) / 4 * np.sqrt(np.clip(17 - np.abs(t - 95), 0, None) / 17)
    full = full - np.where((rh < 13) & (t >= 80) & (t <= 112), dry, 0)
    full = full + np.where((rh > 85) & (t >= 80) & (t <= 87), (rh - 85) / 10 * (87 - t) / 5, 0)
    return (np.where(simple >= 80, full, simple) - 32) / 1.8


def heat_level(celsius: float) -> str:
    f = celsius * 1.8 + 32
    return next(name for top, name in HEAT if f < top)


def _full_moisture(celsius):
    return np.exp(17.625 * celsius / (celsius + 243.04))


def hotter(hourly: pd.DataFrame, now: pd.Timestamp, degrees: float, days: int) -> pd.DataFrame:
    """hourly: temperature and humidity by time. Adds heat for `days`, with the same moisture in the air."""
    d = hourly[(hourly.index > now) & (hourly.index <= now + pd.Timedelta(days=days))]
    t = d["temperature"] + degrees
    rh = d["humidity"] * (_full_moisture(d["temperature"]) / _full_moisture(t))
    return pd.DataFrame({"temperature": t, "humidity": rh, "feels": heat_index(t, rh)}, index=d.index)


def polluted(stations: pd.DataFrame, percent: float) -> pd.DataFrame:
    """The AQI at each rated station after changing PM2.5."""
    out = stations.copy()
    before = out["pm25_24h"].astype(float)
    out["pm25_24h"] = before * (1 + percent / 100)
    out["pm10_24h"] = out["pm10_24h"].astype(float) + (out["pm25_24h"] - before).fillna(0)
    for i, r in out.iterrows():
        subs = {p: aqi.sub_index(p, r[f"{p}_24h"]) for p in aqi.POINTS if pd.notna(r[f"{p}_24h"])}
        main = max(subs, key=subs.get)
        out.loc[i, ["aqi", "main", "category"]] = [round(subs[main]), main, aqi.category(subs[main])]
    return out


def changed_weather(weather: pd.DataFrame, now: pd.Timestamp, wind_percent: float, rain_mm: float) -> pd.DataFrame:
    """The model's weather table with new wind, and rain_mm spread over each 24 hours from now on."""
    out, later = weather.copy(), weather["time"] > now
    out.loc[later, "wind_speed_10m"] = weather.loc[later, "wind_speed_10m"] * (1 + wind_percent / 100)
    out.loc[later, "precipitation"] = weather.loc[later, "precipitation"] + rain_mm / 24
    return out


def outside_learned(city_id: str, weather: pd.DataFrame, now: pd.Timestamp) -> list[str]:
    """Which inputs go beyond the 24-hour weather this city's model has learned from."""
    known = settings()["wind"]["learned"][city_id]
    day = weather[(weather["time"] > now) & (weather["time"] <= now + pd.Timedelta(hours=24))]
    wind, rain, out = day["wind_speed_10m"].mean(), day["precipitation"].sum(), []
    low, high = known["wind"]
    if not low <= wind <= high:
        out.append(f"an average wind of {wind:.0f} km/h (it mostly saw {low:.0f} to {high:.0f})")
    if rain > known["rain_mm"]:
        out.append(f"{rain:.0f} mm of rain in a day (it rarely saw more than {known['rain_mm']})")
    return out
