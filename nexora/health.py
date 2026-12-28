"""How well the data is arriving. Everything here is read from the hourly collector's own history on GitHub."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from nexora import http, live, store
from nexora.config import data_url, load_cities
from nexora.ml import predict, predict_air

SOURCES = {"metar": "Airport reports", "open_meteo": "Open-Meteo", "openaq": "OpenAQ latest readings", "openaq_hours": "OpenAQ hourly averages"}
SAVED, MISSED, NOT_YET = 1, 0, -1
SINCE = pd.Timestamp("2026-12-27T13:00Z")   # the first automatic hourly run. Earlier ones were started by hand
RUN_DONE = 40   # minutes past the hour by which that hour's run (at :17 UTC) has finished


def status() -> tuple[dict | None, bool]:
    """The collector's last word on each source, and whether GitHub failed to answer."""
    def ask():
        r = http.session.get(f"{data_url()}/status.json", timeout=10)
        r.raise_for_status()
        return r.json()
    return live.cached("health-status", timedelta(minutes=5), ask) if data_url() else (None, True)


def history(days: int = 3) -> tuple[pd.DataFrame, bool]:
    """Only what the collector saved, never this computer's own readings."""
    if not data_url():
        return pd.DataFrame(columns=store.COLUMNS), True
    today, frames, failed = datetime.now(timezone.utc).date(), [], False
    for d in range(days):
        day = str(today - timedelta(days=d))
        df, bad = live.cached(f"history:current:{day}", live.KEEP["history"], lambda day=day: live._remote_day("current", day))
        frames.append(df)
        failed |= bad
    return live._join(frames), failed


def hours(df: pd.DataFrame, now: pd.Timestamp, back: int = 48) -> pd.DataFrame:
    """One row a source, one column an hour: did that hour's run save anything new?

    Airports, Open-Meteo and OpenAQ normally have something new every hour. NOT_YET covers hours before the
    collector started and an hour whose run has not finished."""
    end = now.floor("h")
    if now.minute < RUN_DONE:
        end -= pd.Timedelta(hours=1)
    grid = pd.date_range(end - pd.Timedelta(hours=back - 1), end, freq="h")
    out = pd.DataFrame(NOT_YET, index=list(SOURCES), columns=grid)
    for source in SOURCES:
        saved = df.loc[df["source"] == source, "retrieved_at"].dt.floor("h")
        if len(saved):
            out.loc[source] = np.where(grid.isin(saved), SAVED, np.where(grid < max(saved.min(), SINCE), NOT_YET, MISSED))
    return out


def counts(grid: pd.DataFrame) -> pd.DataFrame:
    """Hours expected, hours saved and the hours missed, for each source."""
    return pd.DataFrame([{"source": s, "expected": int((row != NOT_YET).sum()), "saved": int((row == SAVED).sum()),
                          "missed": list(row.index[row == MISSED])} for s, row in grid.iterrows()])


def longest_gap(df: pd.DataFrame, source: str) -> pd.Timedelta | None:
    t = df.loc[df["source"] == source, "retrieved_at"].dt.floor("h").drop_duplicates().sort_values()
    return t.diff().max() if len(t) > 1 else None


def coverage(df: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """What reached the history in the last 24 hours, by city."""
    d = df[df["observed_at"] > now - pd.Timedelta(hours=24)]
    rows = []
    for c in load_cities():
        x = d[d["city_id"] == c.id]
        airport, air = x[(x["source"] == "metar") & (x["metric"] == "temperature")], x[(x["source"] == "openaq") & (x["quality_flag"] == "ok")]
        hourly = x[(x["source"] == "openaq_hours") & (x["metric"] == "pm25_1h")]
        rows.append({"city": c, "airport_hours": airport["observed_at"].dt.floor("h").nunique(),
                     "pm25": air.loc[air["metric"] == "pm25", "location_id"].nunique(), "pm10": air.loc[air["metric"] == "pm10", "location_id"].nunique(),
                     "no2": air.loc[air["metric"] == "no2", "location_id"].nunique(),
                     "hours": float(hourly.groupby("location_id")["observed_at"].nunique().median()) if len(hourly) else None,
                     "suspect": int((x["quality_flag"] != "ok").sum()), "newest": x["observed_at"].max() if len(x) else None})
    return pd.DataFrame(rows)


def scores() -> pd.DataFrame:
    """Test results of every model, next to the best simple method on the same data."""
    names, rows = {c.id: c.name for c in load_cities()}, []
    for city, e in predict.info()["temperature"]["cities"].items():
        simple = min(e[k]["mae"] for k in ("raw", "yesterday", "recent_bias"))
        rows.append({"Model": "Temperature, 24 hours ahead", "City": names[city], "Average miss": e["model"]["mae"], "Best simple method": simple, "Unit": "°C"})
    for city in names:
        meta = predict_air.info(city)
        for h, ahead in predict_air.AHEAD.items():
            if meta:
                t = meta["test"][str(h)]
                rows.append({"Model": f"PM2.5, {ahead} hours ahead", "City": names[city], "Average miss": t["model"]["mae"],
                             "Best simple method": min(t[k]["mae"] for k in ("latest", "yesterday", "day_mean")), "Unit": "µg/m³"})
    out = pd.DataFrame(rows)
    out["Better by"] = (1 - out["Average miss"] / out["Best simple method"]) * 100
    return out
