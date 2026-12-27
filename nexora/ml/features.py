"""One table for training and for live use, so the two can never drift apart.

A row describes hour T. The forecast in it was issued at least 24 hours before T,
and nothing measured later than T minus 25 hours is used.
"""
import numpy as np
import pandas as pd

from nexora.sources.metar import is_raining

LEAD = 25  # hours before T of the newest measurement a prediction may use
FORECAST = {"temperature_2m": "fc_temp", "relative_humidity_2m": "fc_humidity",
            "wind_speed_10m": "fc_wind", "cloud_cover": "fc_cloud",
            "pressure_msl": "fc_pressure", "precipitation": "fc_rain"}
CITIES = ["bengaluru", "chennai", "salem", "mumbai", "delhi", "hyderabad"]
FEATURES = [*FORECAST.values(), "fc_rain_3h", "fc_temp_change_3h", "err_latest", "err_day",
            "err_same_hour", "err_week", "rain_latest", "rain_day",
            "hour_sin", "hour_cos", "year_sin", "year_cos", "city"]


def hourly_observations(reports: pd.DataFrame) -> pd.DataFrame:
    """time, temp, rain from reports with columns valid, temp, rain (0/1).

    temp: the report nearest the hour, at most 10 minutes away.
    rain: 1 if any report in the hour up to T had rain."""
    r = reports.sort_values("valid")
    hour = r["valid"].dt.round("h")
    gap = (r["valid"] - hour).abs()
    near = r.assign(time=hour, gap=gap)[gap <= pd.Timedelta(minutes=10)].dropna(subset=["temp"])
    temp = near.sort_values("gap").drop_duplicates("time").set_index("time")["temp"]
    rain = r.assign(time=r["valid"].dt.ceil("h")).groupby("time")["rain"].max()
    return pd.concat([temp, rain], axis=1, sort=True).sort_index()


def build(forecast: pd.DataFrame, reports: pd.DataFrame, city_id: str) -> pd.DataFrame:
    """One row per forecast hour for one city, indexed by time."""
    fc = forecast.set_index("time")[list(FORECAST)].rename(columns=FORECAST).sort_index()
    fc = fc.asfreq("h")
    df = fc.join(hourly_observations(reports))
    df["fc_rain_3h"] = df["fc_rain"].rolling(3, min_periods=1).sum()
    df["fc_temp_change_3h"] = df["fc_temp"].diff(3)

    err = df["temp"] - df["fc_temp"]
    df["err_latest"] = err.shift(LEAD)
    df["err_day"] = err.shift(LEAD).rolling(24, min_periods=6).mean()
    df["err_same_hour"] = err.shift(48)
    df["err_week"] = pd.concat([err.shift(24 * d) for d in range(2, 9)], axis=1).mean(axis=1)
    df["rain_latest"] = df["rain"].shift(LEAD)
    df["rain_day"] = df["rain"].shift(LEAD).rolling(24, min_periods=6).mean()

    hour = 2 * np.pi * df.index.hour / 24
    day = 2 * np.pi * df.index.day_of_year / 365.25
    df["hour_sin"], df["hour_cos"] = np.sin(hour), np.cos(hour)
    df["year_sin"], df["year_cos"] = np.sin(day), np.cos(day)
    df["city"] = CITIES.index(city_id)

    df["yesterday"] = df["temp"].shift(24)                          # baseline
    df["recent_bias"] = df["fc_temp"] + df["err_week"].fillna(0)    # baseline
    df["city_id"] = city_id
    return df


def from_archive(observations: pd.DataFrame) -> pd.DataFrame:
    """Iowa State archive rows in the shape build() expects."""
    return pd.DataFrame({
        "valid": observations["valid"], "temp": observations["tmpc"],
        "rain": observations["wxcodes"].fillna("").map(is_raining)})
