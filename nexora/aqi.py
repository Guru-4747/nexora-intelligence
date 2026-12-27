"""India's National Air Quality Index from 24-hour averages.

Rules from CPCB: at least 16 hours of data per pollutant, at least three
pollutants, one of them PM2.5 or PM10, and the worst sub-index is the AQI.
We have PM2.5, PM10 and NO2 only. CPCB also uses ozone, CO, SO2, ammonia and
lead where measured, so its number can be higher than ours.
"""
import pandas as pd

BANDS = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"),
         (400, "Very poor"), (500, "Severe")]
INDEX = [0, 50, 100, 200, 300, 400, 500]
# 24-hour averages in µg/m³ at each index step. The table has no top for Severe;
# the last number is the one CPCB's calculator uses to reach 500.
POINTS = {"pm25": [0, 30, 60, 90, 120, 250, 380],
          "pm10": [0, 50, 100, 250, 350, 430, 510],
          "no2": [0, 40, 80, 180, 280, 400, 520]}
MIN_HOURS = 16


def sub_index(pollutant: str, average: float) -> float:
    c = POINTS[pollutant]
    if average >= c[-1]:
        return 500.0
    i = next(k for k in range(1, 7) if average <= c[k])
    return INDEX[i - 1] + (average - c[i - 1]) * (INDEX[i] - INDEX[i - 1]) / (c[i] - c[i - 1])


def category(value: float) -> str:
    return next(name for top, name in BANDS if round(value) <= top)


def stations(hours: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """One row per station from hourly averages (source openaq_hours).

    The 24 hours end at the station's newest hour, which must be under 6 hours old."""
    cols = ["city_id", "location_id", "location_name", "latitude", "longitude", "until", "aqi", "main",
            "category", "pm25_24h", "pm10_24h", "no2_24h", "hours"]
    if hours.empty:
        return pd.DataFrame(columns=cols)
    d = hours[(hours["quality_flag"] == "ok") & (hours["unit"] == "µg/m³")].copy()
    d["pollutant"] = d["metric"].str.removesuffix("_1h")
    d = d[d["pollutant"].isin(POINTS)].assign(hour=lambda x: x["observed_at"].dt.floor("h"))
    d = d.sort_values("retrieved_at").drop_duplicates(["location_id", "pollutant", "hour"], keep="last")
    rows = []
    for (city, place), g in d.groupby(["city_id", "location_id"]):
        end = g["hour"].max()
        if now - end > pd.Timedelta(hours=6):
            continue
        day = g[g["hour"] > end - pd.Timedelta(hours=24)]
        s = day.groupby("pollutant")["value"].agg(["mean", "size"])
        s = s[s["size"] >= MIN_HOURS]
        subs = {p: sub_index(p, m) for p, m in s["mean"].items()}
        value, main = None, None
        if len(subs) >= 3 and ("pm25" in subs or "pm10" in subs):
            main = max(subs, key=subs.get)
            value = round(subs[main])
        first = g.iloc[-1]
        rows.append({"city_id": city, "location_id": place, "location_name": first["location_name"],
                     "latitude": first["latitude"], "longitude": first["longitude"], "until": end,
                     "aqi": value, "main": main, "category": category(value) if value is not None else None,
                     **{f"{p}_24h": s["mean"].get(p) for p in POINTS},
                     "hours": int(day.groupby("pollutant").size().max())})
    return pd.DataFrame(rows, columns=cols)
