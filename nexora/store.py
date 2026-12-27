"""History on disk: one Parquet file per UTC day.

data/current/2026-12-27.parquet    measurements and model estimates
data/forecast/2026-12-27.parquet   forecasts, by the day they were issued
"""
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from nexora.config import data_dir
from nexora.schema import DataType, Record

KEY = ["source", "city_id", "location_id", "metric", "data_type", "observed_at"]
COLUMNS = list(Record.model_fields)


def _write(df: pd.DataFrame, path: Path) -> None:
    """Write to a temporary file first, so a crash cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, path)


def _merge(new: pd.DataFrame, path: Path, key: list) -> int:
    old = pd.read_parquet(path) if path.exists() else new.iloc[0:0]
    both = pd.concat([old, new], ignore_index=True) if len(old) else new
    # An unchanged reading keeps its first row. A corrected one replaces it.
    both = both.drop_duplicates(key + ["value"], keep="first").drop_duplicates(key, keep="last")
    both = both.sort_values(key).reset_index(drop=True)
    if len(old) and both.equals(old):
        return 0
    _write(both, path)
    return len(both) - len(old)


def to_frame(records: list[Record]) -> pd.DataFrame:
    df = pd.DataFrame([r.model_dump(mode="python") for r in records], columns=COLUMNS)
    df["data_type"] = df["data_type"].map(str)
    for c in ("observed_at", "retrieved_at"):
        df[c] = pd.to_datetime(df[c], utc=True).dt.as_unit("ms")
    return df


def save(records: list[Record], root: Path | None = None) -> int:
    """Add records to the history. Returns how many rows were new."""
    if not records:
        return 0
    root = root or data_dir()
    df = to_frame(records)
    added = 0
    is_fc = df["data_type"] == DataType.FORECAST.value
    for day, part in df[~is_fc].groupby(df["observed_at"].dt.strftime("%Y-%m-%d")):
        added += _merge(part, root / "current" / f"{day}.parquet", KEY)
    # Keep one forecast per six-hour block: enough to score it later, without
    # saving nearly the same numbers every hour.
    fc = df[is_fc].copy()
    fc["issue_block"] = fc["retrieved_at"].dt.floor("6h")
    for day, part in fc.groupby(fc["retrieved_at"].dt.strftime("%Y-%m-%d")):
        path = root / "forecast" / f"{day}.parquet"
        if path.exists():
            have = set(pd.read_parquet(path, columns=["issue_block"])["issue_block"])
            part = part[~part["issue_block"].isin(have)]
        if len(part):
            added += _merge(part, path, KEY + ["issue_block"])
    return added


def load(kind: str = "current", days: int = 2, root: Path | None = None) -> pd.DataFrame:
    """The last `days` UTC days of 'current' or 'forecast'."""
    root = root or data_dir()
    today = datetime.now(timezone.utc).date()
    paths = [root / kind / f"{today - timedelta(days=d)}.parquet" for d in range(days)]
    frames = [pd.read_parquet(p) for p in paths if p.exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)


def latest(df: pd.DataFrame) -> pd.DataFrame:
    """The newest row for each metric at each location."""
    if df.empty:
        return df
    return df.sort_values("observed_at").groupby(
        ["source", "city_id", "location_id", "metric"], as_index=False).tail(1)


def coverage(root: Path | None = None) -> pd.DataFrame:
    """Locations that reported in the last 24 hours, per city and source."""
    df = load("current", 2, root)
    if df.empty:
        return pd.DataFrame(columns=["city_id", "source", "locations", "readings"])
    df = df[df["observed_at"] > pd.Timestamp.now("UTC") - pd.Timedelta(hours=24)]
    return df.groupby(["city_id", "source"]).agg(
        locations=("location_id", "nunique"), readings=("value", "size")).reset_index()


def export_sqlite(root: Path | None = None) -> Path:
    """Copy the whole history into one SQLite file for ad-hoc SQL."""
    root = root or data_dir()
    out = root / "nexora.sqlite"
    con = sqlite3.connect(out)
    try:
        for kind in ("current", "forecast"):
            frames = [pd.read_parquet(p) for p in sorted((root / kind).glob("*.parquet"))]
            if frames:
                df = pd.concat(frames, ignore_index=True)
                for c in df.select_dtypes("datetimetz"):
                    df[c] = df[c].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                df.to_sql(kind, con, if_exists="replace", index=False)
    finally:
        con.close()
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["export-sqlite"]:
        print("Wrote", export_sqlite())
    else:
        print("Usage: python -m nexora.store export-sqlite")
