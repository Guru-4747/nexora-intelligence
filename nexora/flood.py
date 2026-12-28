"""Flood susceptibility for each city: the saved terrain map, plus the rain forecast.

This is a ranking of places against each other. It is not a flood forecast.
"""
import json
from functools import lru_cache

import numpy as np
import pandas as pd
import yaml

from nexora.config import ROOT
from nexora.sources.openaq import distance_km

REASONS = {
    "low": lambda r: f"about {r.below_m:.0f} m lower than the land around it" if r.below_m >= 1 else
    "lower than most areas compared with the land around it",
    "above_drain": lambda r: f"on average {f'only {r.above_drain_m:.0f} m' if r.above_drain_m >= 1 else 'less than 1 m'} above the nearest natural channel",
    "near_drain": lambda r: f"on average {r.drain_m:.0f} m from a mapped drain, stream or river",
    "upstream": lambda r: f"{r.upstream_km2:.0f} km² of land drains through it"}


@lru_cache
def shapes(city_id: str) -> dict:
    return json.loads((ROOT / f"maps/{city_id}_flood.geojson").read_text(encoding="utf-8"))


@lru_cache
def info(city_id: str) -> dict:
    return json.loads((ROOT / f"maps/{city_id}_flood.json").read_text(encoding="utf-8"))


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "config/flood.yaml").read_text(encoding="utf-8"))


@lru_cache
def _areas(city_id: str) -> pd.DataFrame:
    return pd.DataFrame([{"cell": f["id"], **f["properties"]} for f in shapes(city_id)["features"]])


def areas(city_id: str) -> pd.DataFrame:
    return _areas(city_id).copy()


def points(city_id: str) -> pd.DataFrame | None:
    path = ROOT / f"maps/{city_id}_flood_points.csv"
    return pd.read_csv(path) if path.exists() else None


def checked(city_id: str) -> bool:
    """True only where the map clearly beat chance on a list of real flood points."""
    return info(city_id).get("score", {}).get("auc_95", [0])[0] > 0.5


def trust(city_id: str) -> str:
    """One or two sentences on how far to trust this city's map."""
    m = info(city_id)
    if checked(city_id):
        return f"Tested on {m['points_inside']} flood points {m['list']['by']} listed in {m['list']['year']}, and clearly better than chance."
    if "score" in m:
        return (f"In a small test on {m['points_inside']} places {m['list']['by']} listed in {m['list']['year']}, "
                "it did no better than chance. Read it as a description of the land, not a guide to flooding.")
    return "Not tested, because we found no public list of flood points with locations for this city. Use it as a rough guide."


def gaps(city_id: str) -> list[str]:
    """Things about this city that make the map weaker."""
    df, out = _areas(city_id), []
    if info(city_id)["coastal"]:
        out.append("Tides and storm surge are not included, and they matter in a coastal city.")
    if df["above_drain_m"].median() < 5:
        out.append("The city is very flat. Satellite heights can be wrong by a few metres, as much as the differences between areas.")
    if df["drain_m"].median() > 1000:
        out.append("OpenStreetMap shows few drains and streams here, so the distance-to-drain factor is weak.")
    return out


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


def at(city_id: str, lat: float, lon: float):
    """The area containing a point, or None outside the city."""
    df = _areas(city_id)
    near = df[(df["lat"] - lat).abs().lt(0.02) & (df["lon"] - lon).abs().lt(0.02)]
    if near.empty:
        return None
    km = near.apply(lambda r: distance_km(lat, lon, r["lat"], r["lon"]), axis=1)
    return next(near.loc[[km.idxmin()]].itertuples()) if km.min() <= 0.62 else None
