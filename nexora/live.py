"""What the app shows: live values first, saved values when a source is down.

The page redraws every minute, but each API is called only when its last answer
is older than the limits below. All visitors share the same answers.
"""
import io
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pandas as pd

from nexora import http, store
from nexora.config import data_url, load_cities
from nexora.sources import metar, open_meteo

log = logging.getLogger("nexora")
KEEP = {"metar": timedelta(minutes=10), "open_meteo": timedelta(minutes=15),
        "week": timedelta(minutes=30), "history": timedelta(minutes=10)}
RETRY = timedelta(minutes=2)  # after a failure, wait this long before trying again


@dataclass
class Slot:
    value: object = None
    next_try: datetime = datetime.min.replace(tzinfo=timezone.utc)
    failed: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)


_slots: dict[str, Slot] = {}
_slots_lock = threading.Lock()
_save_lock = threading.Lock()


def reset() -> None:
    _slots.clear()


def cached(key: str, keep: timedelta, fetch) -> tuple[object, bool]:
    """(last good answer or None, whether the latest attempt failed)"""
    with _slots_lock:
        if len(_slots) > 500:  # place searches add up; forget the oldest
            for old in list(_slots)[:250]:
                del _slots[old]
        slot = _slots.setdefault(key, Slot())
    with slot.lock:
        now = datetime.now(timezone.utc)
        if now >= slot.next_try:
            try:
                slot.value, slot.failed = fetch(), False
                slot.next_try = now + keep
            except Exception as e:
                log.warning("%s: %s", key, str(e)[:200])
                slot.failed = True
                slot.next_try = datetime.now(timezone.utc) + RETRY
        return slot.value, slot.failed


def _fetch_and_save(fetch):
    def run():
        records = fetch(load_cities())
        try:
            with _save_lock:
                store.save(records)
        except Exception as e:  # showing the value matters more than saving it
            log.warning("Could not save: %s", e)
        return store.to_frame(records)
    return run


def _remote_day(kind: str, day: str) -> pd.DataFrame:
    r = http.session.get(f"{data_url()}/{kind}/{day}.parquet", timeout=10)
    if r.status_code == 404:
        return pd.DataFrame(columns=store.COLUMNS)
    r.raise_for_status()
    return pd.read_parquet(io.BytesIO(r.content))


def _join(frames: list) -> pd.DataFrame:
    frames = [f[store.COLUMNS] for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=store.COLUMNS)
    return pd.concat(frames, ignore_index=True).sort_values("retrieved_at")


def history(kind: str = "current", days: int = 3) -> tuple[pd.DataFrame, bool]:
    """Saved values from this computer and from the hourly collector on GitHub."""
    frames, failed = [store.load(kind, days)], False
    if data_url():
        today = datetime.now(timezone.utc).date()
        names = [str(today - timedelta(days=d)) for d in range(days)]
        with ThreadPoolExecutor(4) as pool:
            for df, bad in pool.map(lambda day: cached(
                    f"history:{kind}:{day}", KEEP["history"], lambda: _remote_day(kind, day)), names):
                frames.append(df)
                failed |= bad
    return _join(frames).drop_duplicates(store.KEY, keep="last"), failed


def snapshot() -> tuple[pd.DataFrame, list[str]]:
    """The newest value of everything, and the sources that did not answer."""
    with ThreadPoolExecutor(3) as pool:
        m = pool.submit(cached, "metar", KEEP["metar"], _fetch_and_save(metar.fetch))
        o = pool.submit(cached, "open_meteo", KEEP["open_meteo"], _fetch_and_save(open_meteo.fetch))
        h = pool.submit(history)
        (m_df, m_bad), (o_df, o_bad), (h_df, h_bad) = m.result(), o.result(), h.result()
    df = _join([h_df, m_df, o_df])
    df = df[(df["data_type"] != "forecast") & (df["source"] != "openaq_hours")]
    down = [n for n, bad in (("metar", m_bad), ("open_meteo", o_bad), ("history", h_bad)) if bad]
    return store.latest(df), down


def measured_week(city) -> tuple[pd.DataFrame, bool]:
    """Seven days of airport readings. Falls back to whatever has been saved."""
    df, failed = cached(f"week:{city.id}", KEEP["week"],
                        lambda: store.to_frame(metar.fetch([city], hours=168)))
    if df is None:
        df, _ = history("current", 8)
        df = df[(df["source"] == "metar") & (df["city_id"] == city.id)]
    start = pd.Timestamp.now("UTC") - pd.Timedelta(days=7)
    return df[df["observed_at"] >= start].sort_values("observed_at"), failed


def forecast(city) -> tuple[pd.DataFrame, bool]:
    """Future hours only. Falls back to the newest saved forecast."""
    df, failed = cached("open_meteo", KEEP["open_meteo"], _fetch_and_save(open_meteo.fetch))
    if df is None:
        df, _ = history("forecast", 3)
    df = df[(df["data_type"] == "forecast") & (df["city_id"] == city.id)
            & (df["observed_at"] > pd.Timestamp.now("UTC"))]
    return (df.sort_values("retrieved_at").drop_duplicates(["metric", "observed_at"], keep="last")
            .sort_values("observed_at")), failed
