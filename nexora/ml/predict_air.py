"""Live PM2.5 forecast for each city with a model, and readings that look out of place in any city."""
import json
from datetime import timedelta

import joblib
import numpy as np
import pandas as pd

from nexora import http, live
from nexora.ml import air_features as F
from nexora.ml import train_air

WEATHER_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
AHEAD = {9: 6, 27: 24}  # hours after the newest reading: roughly hours from now
_models = {}


def info(city_id: str) -> dict | None:
    """Test results and which method to show, or None where the city has no model."""
    path = train_air.MODELS / f"pm25_{city_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _weather(city) -> pd.DataFrame:
    names = [*F.WEATHER, "wind_direction_10m"]
    h = http.get_json(WEATHER_URL, {
        "latitude": city.latitude, "longitude": city.longitude, "timezone": "UTC", "past_days": 2,
        "forecast_days": 3, "hourly": ",".join(f"{v}_previous_day1" for v in names)})["hourly"]
    df = pd.DataFrame(h).rename(columns=lambda c: c.replace("_previous_day1", ""))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.dropna()


def forecast(hours: pd.DataFrame, weather: pd.DataFrame, now: pd.Timestamp, city_id: str) -> pd.DataFrame:
    """A row per station and horizon, for stations heard from in the last 6 hours."""
    d = hours[(hours["metric"] == "pm25_1h") & (hours["quality_flag"] == "ok")]
    g = F.grid(d.rename(columns={"observed_at": "time", "location_id": "station", "value": "pm25"}))
    where = d.groupby("location_id")[["latitude", "longitude"]].first()
    if g.empty:
        return pd.DataFrame()
    df = pd.concat([F.build(g, weather, where, h) for h in F.HORIZONS])
    df = df[df["t0"] == df.groupby("station")["t0"].transform("max")]
    df = df[(now - df["t0"] <= pd.Timedelta(hours=6)) & (df["time"] > now) & df["mean24"].notna()].copy()
    if df.empty:
        return df
    if city_id not in _models:
        _models[city_id] = joblib.load(train_air.MODELS / f"pm25_{city_id}.joblib")
    df["model"] = train_air.predict(_models[city_id], df)
    df["best"] = np.nan
    for h, method in info(city_id)["use"].items():
        rows = df["horizon"] == int(h)
        df.loc[rows, "best"] = df.loc[rows, train_air.METHODS[method]]
    df["best"] = df["best"].fillna(df["model"])
    df["name"] = df["station"].map(d.groupby("location_id")["location_name"].last())
    return df


def weather(city) -> tuple[pd.DataFrame | None, bool]:
    return live.cached(f"air-weather:{city.id}", timedelta(minutes=60), lambda: _weather(city))


def outlook(city, hours: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    if info(city.id) is None:
        return pd.DataFrame(), False
    table, down = weather(city)
    if table is None:
        return pd.DataFrame(), down
    return forecast(hours, table, pd.Timestamp.now("UTC"), city.id), down


def unusual(hours: pd.DataFrame, last: int = 6) -> pd.DataFrame:
    """PM2.5 hours where a station suddenly parts from the rest of its city.

    Compares each station with the city's middle value, so bad air everywhere is
    not flagged. Flags over 2.5 times the station's usual gap, and over 6 times its
    usual wobble in the 24 hours before. In 22 months of Delhi data that was 0.2% of readings."""
    d = hours[hours["metric"] == "pm25_1h"]
    if d.empty:
        return pd.DataFrame()
    g = F.grid(d.rename(columns={"observed_at": "time", "location_id": "station", "value": "pm25"}))
    enough = g.notna().sum(axis=1) >= 4
    mid = g.median(axis=1).where(enough)
    gap = np.log((g + 5).div(mid + 5, axis=0))
    usual = gap.rolling(24, min_periods=16).median().shift(1)
    wobble = ((gap - usual).abs().rolling(24, min_periods=8).median().shift(1) * 1.48).clip(lower=0.1)
    odd = ((gap - usual).abs() > 6 * wobble) & ((gap - usual).abs() > np.log(2.5))
    odd = odd[odd.index > g.index.max() - pd.Timedelta(hours=last)]
    names = d.groupby("location_id")["location_name"].last()
    expected = (np.exp(usual).mul(mid + 5, axis=0) - 5).clip(lower=0)
    return pd.DataFrame([{"station": names[s], "time": t, "value": g.at[t, s], "expected": expected.at[t, s],
                          "city": mid[t]} for t, row in odd.iterrows() for s in row.index[row]])
