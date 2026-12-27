"""Download hourly PM2.5 history for one city's stations, and matching past forecasts.

    python scripts/download_air_history.py OUTPUT_FOLDER delhi
"""
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402
from nexora.config import load_cities, openaq_key  # noqa: E402
from nexora.sources import openaq  # noqa: E402

START = datetime(2024, 1, 20, tzinfo=timezone.utc)
PAUSE = 1.6  # leaves room for the hourly collector, which shares the key
VARIABLES = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_direction_10m",
             "cloud_cover", "pressure_msl", "precipitation", "boundary_layer_height"]


def get(path, params):
    for attempt in range(5):
        time.sleep(PAUSE + 20 * attempt)
        try:
            return http.get_json(openaq.URL + path, params, {"X-API-Key": openaq_key()}, timeout=60)
        except Exception as e:
            print("retry", path, str(e)[:120], flush=True)
    return None


def sensor_hours(sensor: int, end: datetime) -> list:
    rows, page = [], 1
    while True:
        data = get(f"/sensors/{sensor}/hours", {
            "datetime_from": START.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": 1000, "page": page})
        if data is None:
            print("gave up on sensor", sensor, "page", page)
            return rows
        if page == 1 and data["results"]:
            print("sample", data["results"][0])
        for r in data["results"]:
            rows.append((r["period"]["datetimeTo"]["utc"], r["value"],
                         (r.get("coverage") or {}).get("percentComplete")))
        if len(data["results"]) < 1000:
            return rows
        page += 1


def main(out: Path, city_id: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    city = next(c for c in load_cities() if c.id == city_id)
    now = datetime.now(timezone.utc)
    end = now.replace(minute=0, second=0, microsecond=0)
    stations = openaq.active_stations(get("/locations", {"bbox": openaq.bbox(city), "limit": 1000}), city, now)
    parts = []
    for s in stations:
        for x in s["sensors"]:
            if x["parameter"]["name"] != "pm25":
                continue
            rows = sensor_hours(x["id"], end)
            df = pd.DataFrame(rows, columns=["time", "pm25", "complete"])
            parts.append(df.assign(station=s["id"], sensor=x["id"], name=s["name"],
                                   latitude=s["coordinates"]["latitude"], longitude=s["coordinates"]["longitude"]))
            print(f"{s['name'][:45]:45} {len(df):6} hours", *(df["time"].iloc[[0, -1]] if len(df) else []), flush=True)
    air = pd.concat(parts, ignore_index=True)
    air["time"] = pd.to_datetime(air["time"], utc=True)
    air.to_parquet(out / "pm25.parquet", index=False, compression="zstd")

    frames, start = [], START
    while start <= now:
        stop = min(start + timedelta(days=180), now)
        h = http.get_json("https://previous-runs-api.open-meteo.com/v1/forecast", {
            "latitude": city.latitude, "longitude": city.longitude, "timezone": "UTC",
            "hourly": ",".join(f"{v}_previous_day1" for v in VARIABLES),
            "start_date": f"{start:%Y-%m-%d}", "end_date": f"{stop:%Y-%m-%d}"}, timeout=90)["hourly"]
        frames.append(pd.DataFrame(h))
        start = stop + timedelta(days=1)
        time.sleep(1)
    fc = pd.concat(frames, ignore_index=True).rename(columns=lambda c: c.replace("_previous_day1", ""))
    fc["time"] = pd.to_datetime(fc["time"], utc=True)
    print(fc.notna().mean().round(3).to_dict())
    fc.to_parquet(out / "weather.parquet", index=False, compression="zstd")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
