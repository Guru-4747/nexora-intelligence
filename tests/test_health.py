from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nexora import health, http, live, store
from nexora.ml import train, train_air
from tests.test_core import rec

NOW = pd.Timestamp("2026-12-30T13:50Z")


def run_at(*hours_ago, source="open_meteo", **kw):
    t = NOW.floor("h") + pd.Timedelta(minutes=18)
    return [rec(source=source, t=(t - pd.Timedelta(hours=h)).to_pydatetime(), **kw) for h in hours_ago]


def test_a_missed_hour_is_shown_and_hours_before_the_start_are_not():
    df = store.to_frame(run_at(0, 1, 2, 4, 5))
    row = health.hours(df, NOW, 12).loc["open_meteo"]
    assert row.tolist() == [health.NOT_YET] * 6 + [1, 1, 0, 1, 1, 1]
    n = health.counts(health.hours(df, NOW, 12)).set_index("source").loc["open_meteo"]
    assert (n["expected"], n["saved"], len(n["missed"])) == (6, 5, 1)


def test_an_unfinished_hour_is_not_a_miss():
    early = NOW.floor("h") + pd.Timedelta(minutes=20)
    df = store.to_frame(run_at(1, 2))
    assert health.hours(df, early, 2).loc["open_meteo"].tolist() == [1, 1]


def test_scores_cover_every_model():
    t = health.scores()
    assert len(t) == 6 + 2 * 5 and (t["Better by"] > 0).all()


@pytest.fixture
def github(monkeypatch, tmp_path):
    import io
    now = pd.Timestamp.now("UTC").to_pydatetime()
    rows = [rec(t=now - timedelta(hours=h)) for h in range(5)] + [rec(source="open_meteo", data_type="model_estimate", t=now - timedelta(hours=h)) for h in (0, 1, 3, 4)]
    buf = io.BytesIO()
    store.to_frame(rows).to_parquet(buf)
    state = {"metar": ("ok", now), "open_meteo": ("failed", now - timedelta(hours=3)), "openaq": ("skipped", None)}
    status = {k: {"last_run": now.isoformat(), "last_success": g and g.isoformat(), "state": s, "detail": "HTTP 502"} for k, (s, g) in state.items()}

    def get(url, **kw):
        if url.endswith("status.json"):
            return SimpleNamespace(json=lambda: status, raise_for_status=lambda: None, status_code=200)
        ok = url.endswith(f"/current/{now.date()}.parquet")
        return SimpleNamespace(status_code=200 if ok else 404, content=buf.getvalue(), raise_for_status=lambda: None)
    monkeypatch.setattr(http.session, "get", get)
    monkeypatch.setattr(live, "snapshot", lambda: (store.to_frame(rows), ["open_meteo"]))


def test_page(github):
    from tests.test_app import cards, show
    at = show("views/health.py")
    assert cards(at) == {"Airport reports": "Working", "Open-Meteo": "Failed", "OpenAQ latest readings": "Skipped"}
    text = " ".join(m.value for m in at.markdown)
    listed = " ".join(str(h.proto) for h in at.get("html"))
    assert "Missed:" in listed and "not answering" in text and "Not every source" in at.warning[0].value


def test_page_offline():
    from tests.test_app import show
    assert "did not answer" in show("views/health.py").warning[0].value


def test_temperature_split_is_in_time_order():
    df = pd.DataFrame({"x": 1}, index=pd.date_range("2024-01-01", periods=24 * 100, freq="h", tz="UTC").repeat(2))
    a, b, c = train.split(df)
    assert a.index.max() < b.index.min() and b.index.max() < c.index.min() and len(a) + len(b) + len(c) == len(df)
    assert a.index.max().date() != b.index.min().date()   # a day is never in two parts


def test_air_split_never_shares_an_hour():
    t0 = pd.date_range("2026-01-01", periods=500, freq="h", tz="UTC")
    df = pd.concat([pd.DataFrame({"t0": t0, "time": t0 + pd.Timedelta(hours=h)}) for h in (9, 27)])
    cut = pd.Timestamp("2026-01-15", tz="UTC")
    past, test = train_air.split(df, cut)
    assert past["time"].max() < cut <= test["t0"].min() and not np.isin(test["time"], past["time"]).any()
