"""Download hourly PM2.5 history for each city's stations, and matching past forecasts.

    python scripts/download_air_history.py OUTPUT_FOLDER delhi mumbai
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402
from nexora.config import load_cities  # noqa: E402
from nexora.sources import openaq  # noqa: E402

START = datetime(2025, 2, 18, tzinfo=timezone.utc)
VARIABLES = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_direction_10m",
             "cloud_cover", "pressure_msl", "precipitation", "boundary_layer_height"]


def sensor_window(api, job) -> list:
    """Hourly averages of one sensor for up to 40 days. Longer requests time out."""
    sensor, start, stop = job
    for attempt in range(4):
        time.sleep(5 * attempt)
        try:
            data = api.get(f"/sensors/{sensor}/hours", {
                "datetime_from": f"{start:%Y-%m-%dT%H:%M:%SZ}", "datetime_to": f"{stop:%Y-%m-%dT%H:%M:%SZ}",
                "limit": 1000}, timeout=60)
            return [(sensor, r["period"]["datetimeTo"]["utc"], r["value"],
                     (r.get("coverage") or {}).get("percentComplete")) for r in data["results"]]
        except Exception as e:
            error = str(e)[:100]
    print("gave up", sensor, f"{start:%Y-%m-%d}", error, flush=True)
    return []


def main(out: Path, city_id: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    city = next(c for c in load_cities() if c.id == city_id)
    now = datetime.now(timezone.utc)
    end = now.replace(minute=0, second=0, microsecond=0)
    api = openaq._Client()
    sensors = {x["id"]: s for s in api.stations(city) for x in s["sensors"] if x["parameter"]["name"] == "pm25"}
    jobs, start = [], START
    while start < end:
        stop = min(start + timedelta(days=40), end)
        jobs += [(k, start, stop) for k in sensors]
        start = stop
    print(len(sensors), "sensors,", len(jobs), "requests", flush=True)
    rows = []
    with ThreadPoolExecutor(5) as pool:
        for n, found in enumerate(pool.map(lambda j: sensor_window(api, j), jobs), 1):
            rows += found
            if n % 100 == 0:
                print(n, "done,", len(rows), "hours", flush=True)
    air = pd.DataFrame(rows, columns=["sensor", "time", "pm25", "complete"]).drop_duplicates(["sensor", "time"])
    air["station"] = air["sensor"].map(lambda k: sensors[k]["id"])
    air["name"] = air["sensor"].map(lambda k: sensors[k]["name"])
    for c in ("latitude", "longitude"):
        air[c] = air["sensor"].map(lambda k: sensors[k]["coordinates"][c])
    print(air.groupby("name")["time"].agg(["size", "min", "max"]).to_string())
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
    for name in sys.argv[2:]:
        print("==", name, flush=True)
        main(Path(sys.argv[1]) / name, name)
