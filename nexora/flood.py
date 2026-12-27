"""Bengaluru flood susceptibility: the saved terrain map, plus the rain forecast.

This is a ranking of places against each other. It is not a flood forecast.
"""
import json
from functools import lru_cache

import numpy as np
import pandas as pd
import yaml

from nexora.config import ROOT
from nexora.sources.openaq import distance_km

CITY = "bengaluru"
REASONS = {
    "low": lambda r: f"about {r.below_m:.0f} m lower than the land around it" if r.below_m >= 1 else
    "lower than most areas compared with the land around it",
    "above_drain": lambda r: f"on average only {r.above_drain_m:.0f} m above the nearest natural channel",
    "near_drain": lambda r: f"on average {r.drain_m:.0f} m from a mapped drain, stream or river",
    "upstream": lambda r: f"{r.upstream_km2:.0f} km² of land drains through it"}


@lru_cache
def shapes() -> dict:
    return json.loads((ROOT / "maps/bengaluru_flood.geojson").read_text())


@lru_cache
def info() -> dict:
    return json.loads((ROOT / "maps/bengaluru_flood.json").read_text())


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "config/flood.yaml").read_text())


@lru_cache
def _areas() -> pd.DataFrame:
    return pd.DataFrame([{"cell": f["id"], **f["properties"]} for f in shapes()["features"]])


def areas() -> pd.DataFrame:
    return _areas().copy()


def points() -> pd.DataFrame:
    return pd.read_csv(ROOT / "maps/bengaluru_flood_points.csv")


def band(score: float) -> str:
    return ("Highest fifth" if score > 80 else "Above average" if score > 60 else "Average" if score > 40
            else "Below average" if score > 20 else "Lowest fifth")


def reasons(row, most: int = 2) -> list[str]:
    """The strongest factors that push this area up, if any do."""
    ranked = sorted(REASONS, key=lambda k: -getattr(row, f"rank_{k}"))
    return [REASONS[k](row) for k in ranked[:most] if getattr(row, f"rank_{k}") >= 0.6]


def rain_ahead(forecast: pd.DataFrame, now: pd.Timestamp, hours: int = 24) -> tuple[float, int]:
    """(mm of rain, hours covered) in the next 24 hours."""
    d = forecast[(forecast["metric"] == "precipitation_1h") & (forecast["observed_at"] > now)
                 & (forecast["observed_at"] <= now + pd.Timedelta(hours=hours))]
    return float(d["value"].sum()), len(d)


def with_rain(score: pd.Series, mm: float) -> pd.Series:
    """Terrain score scaled by rain. No rain gives 0; full_rain_mm or more gives the terrain score."""
    return (score * float(np.clip(mm / settings()["full_rain_mm"], 0, 1))).round().astype(int)


def at(lat: float, lon: float):
    """The area containing a point, or None outside the city."""
    df = _areas()
    near = df[(df["lat"] - lat).abs().lt(0.02) & (df["lon"] - lon).abs().lt(0.02)]
    if near.empty:
        return None
    km = near.apply(lambda r: distance_km(lat, lon, r["lat"], r["lon"]), axis=1)
    return next(near.loc[[km.idxmin()]].itertuples()) if km.min() <= 0.62 else None
