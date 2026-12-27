"""Download the history the temperature and rain models learn from.

    python scripts/download_training_data.py OUTPUT_FOLDER

forecasts.parquet     Open-Meteo forecasts issued 24 hours before each hour
observations.parquet  every airport report, from the Iowa State archive
"""
import io
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402
from nexora.config import load_cities  # noqa: E402

START = datetime(2024, 1, 20, tzinfo=timezone.utc)
FORECASTS = "https://previous-runs-api.open-meteo.com/v1/forecast"
ARCHIVE = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
VARIABLES = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "cloud_cover",
             "pressure_msl", "precipitation"]


def airports() -> dict:
    """Airport positions as the Aviation Weather Center reports them."""
    ids = ",".join(c.airport for c in load_cities())
    data = http.get_json("https://aviationweather.gov/api/data/metar",
                         {"ids": ids, "format": "json", "hours": 24})
    return {m["icaoId"]: (m["lat"], m["lon"]) for m in data}


def forecasts(city, lat, lon, end) -> pd.DataFrame:
    parts, start = [], START
    while start <= end:
        stop = min(start + timedelta(days=180), end)
        h = http.get_json(FORECASTS, {
            "latitude": lat, "longitude": lon, "timezone": "UTC",
            "hourly": ",".join(f"{v}_previous_day1" for v in VARIABLES),
            "start_date": f"{start:%Y-%m-%d}", "end_date": f"{stop:%Y-%m-%d}"}, timeout=90)["hourly"]
        parts.append(pd.DataFrame(h))
        start = stop + timedelta(days=1)
        time.sleep(1)
    df = pd.concat(parts, ignore_index=True).rename(columns=lambda c: c.replace("_previous_day1", ""))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.assign(city_id=city.id)


def observations(city, end) -> pd.DataFrame:
    parts = []
    for year in range(START.year, end.year + 1):
        a = max(START, datetime(year, 1, 1, tzinfo=timezone.utc))
        b = min(end + timedelta(days=1), datetime(year + 1, 1, 1, tzinfo=timezone.utc))
        for attempt in range(4):
            time.sleep(2 + 15 * attempt)
            try:
                r = http.session.get(ARCHIVE, timeout=180, params={
                    "station": city.airport, "data": ["tmpc", "wxcodes", "metar"], "tz": "Etc/UTC",
                    "year1": a.year, "month1": a.month, "day1": a.day,
                    "year2": b.year, "month2": b.month, "day2": b.day,
                    "format": "onlycomma", "latlon": "no", "missing": "empty", "trace": "empty",
                    "report_type": [3, 4]})
            except http.requests.RequestException as e:
                print(city.airport, year, type(e).__name__)
                continue
            if r.ok and r.text.startswith("station"):
                break
            print(city.airport, year, r.status_code, r.text[:150])
        else:
            raise RuntimeError(f"No archive data for {city.airport} {year}")
        parts.append(pd.read_csv(io.StringIO(r.text)))
    df = pd.concat(parts, ignore_index=True)
    df["valid"] = pd.to_datetime(df["valid"], utc=True)
    return df.drop_duplicates(["valid", "metar"]).assign(city_id=city.id)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    where, fc, obs = airports(), [], []
    for city in load_cities():
        fc.append(forecasts(city, *where[city.airport], end))
        obs.append(observations(city, end))
        print(f"{city.name:10} {len(fc[-1]):6} forecast hours, {len(obs[-1]):6} reports, "
              f"{obs[-1]['tmpc'].notna().mean():.0%} with a temperature")
    pd.concat(fc, ignore_index=True).to_parquet(out / "forecasts.parquet", index=False, compression="zstd")
    pd.concat(obs, ignore_index=True).to_parquet(out / "observations.parquet", index=False, compression="zstd")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
