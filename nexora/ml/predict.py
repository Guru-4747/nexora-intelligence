"""Run the saved models on live data: the next 24 hours, and the last 7 days scored."""
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import joblib
import pandas as pd

from nexora import http, live
from nexora.ml import features as F
from nexora.ml.train import METHODS, MODELS
from nexora.sources import metar

FORECASTS = "https://previous-runs-api.open-meteo.com/v1/forecast"
_models: dict = {}


def info() -> dict:
    return json.loads((MODELS / "metrics.json").read_text(encoding="utf-8"))


def _model(name: str):
    if name not in _models:
        _models[name] = joblib.load(MODELS / f"{name}.joblib")
    return _models[name]


def _reports(city) -> tuple[pd.DataFrame, float, float]:
    """Ten days of airport reports, and where the airport is."""
    records = metar.fetch([city], hours=240)
    df = pd.DataFrame([(r.observed_at, r.metric, r.value) for r in records],
                      columns=["valid", "metric", "value"]).drop_duplicates(["valid", "metric"], keep="last")
    df = df.pivot(index="valid", columns="metric", values="value").reset_index()
    df["valid"] = pd.to_datetime(df["valid"], utc=True)
    out = pd.DataFrame({"valid": df["valid"], "temp": df.get("temperature"), "rain": df.get("rain_reported")})
    return out, records[-1].latitude, records[-1].longitude


def _forecast(lat: float, lon: float) -> pd.DataFrame:
    """What was forecast for each hour 24 hours before it."""
    h = http.get_json(FORECASTS, {
        "latitude": lat, "longitude": lon, "timezone": "UTC", "past_days": 10, "forecast_days": 3,
        "hourly": ",".join(f"{v}_previous_day1" for v in F.FORECAST)})["hourly"]
    df = pd.DataFrame(h).rename(columns=lambda c: c.replace("_previous_day1", ""))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.dropna(subset=["temperature_2m"])


@dataclass
class Outlook:
    hours: pd.DataFrame   # indexed by time: temp, fc_temp, yesterday, recent_bias, model, best, rain, rain_p
    now: datetime
    best: str             # which method this city uses: model, recent_bias or raw

    @property
    def ahead(self) -> pd.DataFrame:
        return self.hours[(self.hours.index > self.now)
                          & (self.hours.index <= self.now + timedelta(hours=24))]

    @property
    def scored(self) -> pd.DataFrame:
        """Hours of the last 7 days where every method and the real reading exist."""
        d = self.hours[(self.hours.index <= self.now)
                       & (self.hours.index > self.now - timedelta(days=7))]
        return d.dropna(subset=["temp", *METHODS.values()])


def run(forecast: pd.DataFrame, reports: pd.DataFrame, city_id: str, now: datetime) -> Outlook:
    df = F.build(forecast, reports, city_id)
    df = df[df["fc_temp"].notna()].copy()
    df["model"] = df["fc_temp"] + _model("temperature").predict(df[F.FEATURES])
    df["rain_p"] = _model("rain").predict_proba(df[F.FEATURES])[:, 1]
    best = info()["temperature"]["use"][city_id]
    df["best"] = df[METHODS[best]]
    return Outlook(df, now, best)


def outlook(city) -> tuple[Outlook | None, bool]:
    def fetch():
        reports, lat, lon = _reports(city)
        return run(_forecast(lat, lon), reports, city.id, datetime.now(timezone.utc))
    return live.cached(f"outlook:{city.id}", timedelta(minutes=30), fetch)
