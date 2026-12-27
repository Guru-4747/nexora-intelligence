import json
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import requests
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from nexora import collector, config, http, store
from nexora.freshness import badge
from nexora.schema import Record


def rec(**kw):
    t = kw.pop("t", datetime.now(timezone.utc) - timedelta(minutes=10))
    return Record(**{**dict(
        city_id="bengaluru", location_id="VOBL", location_name="Airport", latitude=13, longitude=77,
        metric="temperature", value=26, unit="°C", observed_at=t, retrieved_at=t + timedelta(minutes=5),
        source="metar", data_type="observed"), **kw})


def test_six_cities():
    assert [c.id for c in config.load_cities()] == [
        "bengaluru", "chennai", "salem", "mumbai", "delhi", "hyderabad"]


@pytest.mark.parametrize("bad", [
    {"source": ""}, {"unit": "°F"}, {"unit": None}, {"value": 99}, {"value": float("nan")},
    {"metric": "vibes"}, {"observed_at": datetime(2026, 1, 1)},
    {"observed_at": datetime.now(timezone.utc) + timedelta(hours=2)}])
def test_bad_records_are_refused(bad):
    with pytest.raises(ValidationError):
        rec(**bad)


@pytest.mark.parametrize("minutes,expected", [
    (0, "Live"), (90, "Live"), (91, "Delayed"), (240, "Delayed"), (241, "Stale")])
def test_badge(minutes, expected):
    now = datetime.now(timezone.utc)
    assert badge("metar", now - timedelta(minutes=minutes), now) == expected
    assert badge("metar", None) == "Unavailable"


def test_saving_twice_adds_nothing():
    r = rec()
    assert store.save([r, r]) == 1
    again = r.model_copy(update={"retrieved_at": r.retrieved_at + timedelta(hours=1)})
    assert store.save([again]) == 0
    assert len(store.load()) == 1


def test_corrected_reading_replaces_the_old_one():
    r = rec()
    store.save([r])
    store.save([r.model_copy(update={"value": 27.0})])
    assert store.load()["value"].tolist() == [27.0]


def test_one_forecast_kept_per_six_hours():
    t = datetime(2026, 12, 27, 1, tzinfo=timezone.utc)
    def fc(issued):
        return rec(source="open_meteo", data_type="forecast", observed_at=t + timedelta(hours=24),
                   retrieved_at=issued)
    assert store.save([fc(t)]) == 1
    assert store.save([fc(t + timedelta(hours=1))]) == 0
    assert store.save([fc(t + timedelta(hours=6))]) == 1


def test_readings_go_to_their_own_day():
    root = config.data_dir()
    store.save([rec(t=datetime(2026, 12, 26, 23, 50, tzinfo=timezone.utc)),
                rec(t=datetime(2026, 12, 27, 0, 10, tzinfo=timezone.utc))])
    assert sorted(p.stem for p in (root / "current").glob("*.parquet")) == ["2026-12-26", "2026-12-27"]
    assert store.export_sqlite().exists()


def test_one_failed_source_does_not_stop_the_rest(monkeypatch):
    def broken(_):
        raise RuntimeError("site down")
    monkeypatch.setattr(collector, "SOURCES", {
        "metar": broken, "open_meteo": lambda _: [rec(source="open_meteo")], "openaq": broken})
    out = collector.run()
    assert [out[n]["state"] for n in ("metar", "open_meteo", "openaq")] == ["failed", "ok", "skipped"]
    assert len(store.load()) == 1
    saved = json.loads((config.data_dir() / "status.json").read_text())
    assert saved["metar"]["last_success"] is None


def test_collector_explains_a_broken_pyarrow(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(SystemExit, match="separate environment"):
        collector.check_setup()


def test_http_retries_three_times_then_gives_up(monkeypatch):
    calls = []
    def down(*a, **k):
        calls.append(k["timeout"])
        raise requests.Timeout()
    monkeypatch.setattr(http.session, "get", down)
    monkeypatch.setattr(http.get_json.retry, "sleep", lambda s: None)
    with pytest.raises(http.Temporary):
        http.get_json("https://example.test")
    assert calls == [10, 10, 10]


def app():
    return AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=30)


def test_app_opens_empty_and_changes_city():
    at = app().run()
    assert not at.exception and at.header[0].value == "Bengaluru"
    at.sidebar.selectbox[0].select("Delhi").run()
    assert at.header[0].value == "Delhi" and "28.6139, 77.2090" in at.sidebar.caption[0].value


def test_app_keeps_saved_values_when_sources_fail(monkeypatch):
    store.save([rec()])
    def broken(_):
        raise RuntimeError("offline")
    monkeypatch.setattr(collector, "SOURCES", {"metar": broken, "open_meteo": broken})
    at = app().run()
    at.sidebar.button[0].click().run()
    assert not at.exception and len(at.sidebar.error) == 2
    row = at.dataframe[0].value.iloc[0]
    assert (row["Value"], row["Type"], row["Status"]) == ("26 °C", "Observed", "Live")
