"""PM2.5 features, shared by training and live use.

t0 is a station's newest hourly reading. Readings reach OpenAQ about three hours
late, so 9 and 27 hours after t0 are about 6 and 24 hours from now. Weather
features are forecasts issued 24 hours before the hour they describe.
"""
import numpy as np
import pandas as pd

HORIZONS = (9, 27)
WEATHER = {"temperature_2m": "temp", "relative_humidity_2m": "humidity", "wind_speed_10m": "wind",
           "cloud_cover": "cloud", "pressure_msl": "pressure", "precipitation": "rain"}
FEATURES = ["horizon", "v0", "lag1", "lag2", "lag3", "lag6", "lag12", "same_hour", "mean6", "mean24", "mean72",
            "trend6", "city0", "city_lag3", "city_mean24", "city_same_hour", "ratio72",
            *[f"wx_{w}" for w in WEATHER.values()], "wx_wind_e", "wx_wind_n",
            "way_wind", "way_rain", "way_humidity", "way_wind_e", "way_wind_n",
            "hour_sin", "hour_cos", "year_sin", "year_cos", "latitude", "longitude"]


def grid(air: pd.DataFrame) -> pd.DataFrame:
    """Hours down, stations across, from columns time, station, pm25."""
    d = air[(air["pm25"] > 0) & (air["pm25"] < 900)].assign(time=lambda x: x["time"].dt.floor("h"))
    return d.pivot_table(index="time", columns="station", values="pm25", aggfunc="mean").asfreq("h")


def weather_table(weather: pd.DataFrame) -> pd.DataFrame:
    w = weather.set_index("time").sort_index().asfreq("h")
    out = w[list(WEATHER)].rename(columns=WEATHER)
    angle = np.deg2rad(w["wind_direction_10m"])
    out["wind_e"], out["wind_n"] = -out["wind"] * np.sin(angle), -out["wind"] * np.cos(angle)
    return out


def build(g: pd.DataFrame, weather: pd.DataFrame, where: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """One row per station and t0. where: latitude and longitude by station."""
    mid = g.median(axis=1).where(g.notna().sum(axis=1) >= 3)
    past = {"v0": g, "lag1": g.shift(1), "lag2": g.shift(2), "lag3": g.shift(3), "lag6": g.shift(6),
            "lag12": g.shift(12), "same_hour": g.shift(-horizon % 24),
            "mean6": g.rolling(6, min_periods=3).mean(), "mean24": g.rolling(24, min_periods=12).mean(),
            "mean72": g.rolling(72, min_periods=24).mean()}
    past["trend6"] = past["v0"] - past["lag6"]
    past["ratio72"] = past["mean72"].div(mid.rolling(72, min_periods=24).mean(), axis=0)
    past["target"] = g.shift(-horizon)
    d = pd.concat({k: v.stack(future_stack=True) for k, v in past.items()}, axis=1)
    d.index.names = ["t0", "station"]
    d = d[d["v0"].notna()].reset_index()

    city = pd.DataFrame({"city0": mid, "city_lag3": mid.shift(3), "city_same_hour": mid.shift(-horizon % 24),
                         "city_mean24": mid.rolling(24, min_periods=12).mean()})
    w = weather_table(weather)
    at = w.shift(-horizon).add_prefix("wx_")
    way = w[["wind", "rain", "humidity", "wind_e", "wind_n"]].rolling(horizon, min_periods=horizon // 2).mean()
    way = way.shift(-horizon).add_prefix("way_")
    d = d.join(city, on="t0").join(at, on="t0").join(way, on="t0").join(where, on="station")

    d["horizon"], d["time"] = horizon, d["t0"] + pd.Timedelta(hours=horizon)
    hour, day = 2 * np.pi * d["time"].dt.hour / 24, 2 * np.pi * d["time"].dt.day_of_year / 365.25
    d["hour_sin"], d["hour_cos"], d["year_sin"], d["year_cos"] = np.sin(hour), np.cos(hour), np.sin(day), np.cos(day)
    return d
