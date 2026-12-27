"""The one record shape every source must return.

A value with no source, unit or time cannot be created, so it can never reach
the dashboard or the ML data.
"""
import math
from datetime import datetime, timedelta, timezone
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator, model_validator


class DataType(StrEnum):
    OBSERVED = "observed"              # measured by an instrument
    MODEL_ESTIMATE = "model_estimate"  # a model's value for now
    FORECAST = "forecast"              # a model's value for a future time
    HISTORICAL = "historical"
    SIMULATED = "simulated"


# metric: (allowed units, lowest possible, highest possible, suspicious at or above)
METRICS = {
    "temperature": ({"°C"}, -30, 60, None),
    "dew_point": ({"°C"}, -60, 40, None),
    "humidity": ({"%"}, 0, 100, None),
    "wind_speed": ({"km/h"}, 0, 400, None),
    "pressure": ({"hPa"}, 850, 1100, None),
    "rain_reported": ({"yes/no"}, 0, 1, None),
    "precipitation_15min": ({"mm"}, 0, 200, None),
    "precipitation_1h": ({"mm"}, 0, 400, None),
    "pm25": ({"µg/m³"}, 0, 2000, 900),
    "pm10": ({"µg/m³"}, 0, 3000, 900),
    "no2": ({"µg/m³", "ppb", "ppm"}, 0, 2000, None),
    "pm25_1h": ({"µg/m³"}, 0, 2000, 900),  # averages of one hour
    "pm10_1h": ({"µg/m³"}, 0, 3000, 900),
    "no2_1h": ({"µg/m³", "ppb", "ppm"}, 0, 2000, None),
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    city_id: str
    location_id: str
    location_name: str
    latitude: float
    longitude: float
    metric: str
    value: float
    unit: str
    observed_at: AwareDatetime   # the time the value describes
    retrieved_at: AwareDatetime  # the time we downloaded it
    source: str
    data_type: DataType
    model_version: str = ""
    quality_flag: str = "ok"
    coverage_note: str = ""

    @field_validator("observed_at", "retrieved_at")
    @classmethod
    def to_utc(cls, v: datetime) -> datetime:
        return v.astimezone(timezone.utc)

    @model_validator(mode="before")
    @classmethod
    def flag_suspect(cls, d):
        rule = METRICS.get(d.get("metric"))
        if rule and rule[3] is not None and d.get("value") is not None and d["value"] >= rule[3]:
            d = {**d, "quality_flag": "suspect"}
        return d

    @model_validator(mode="after")
    def check(self):
        if self.metric not in METRICS:
            raise ValueError(f"unknown metric {self.metric!r}")
        units, low, high, _ = METRICS[self.metric]
        if self.unit not in units:
            raise ValueError(f"{self.metric} cannot be in {self.unit!r}")
        if not math.isfinite(self.value) or not low <= self.value <= high:
            raise ValueError(f"{self.metric} = {self.value} is outside {low} to {high}")
        for name in ("city_id", "location_id", "source"):
            if not getattr(self, name):
                raise ValueError(f"{name} is empty")
        grace = timedelta(minutes=20)
        if self.data_type != DataType.FORECAST and self.observed_at > self.retrieved_at + grace:
            raise ValueError("only a forecast may describe the future")
        return self
