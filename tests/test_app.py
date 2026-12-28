"""The pages, run with fake sources."""
import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from nexora import config, http, live, store
from nexora.sources import metar, open_meteo
from tests.test_core import rec


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


def pm(station, value, **kw):
    return rec(source="openaq", location_id=station, location_name=station, metric="pm25",
               value=value, unit="µg/m³", **kw)


def show(path="app.py", city=None):
    at = AppTest.from_file(str(config.ROOT / path), default_timeout=60)
    if city:
        at.session_state["city"] = city
    at.run()
    assert not at.exception
    return at


def choose(at, key, value):
    """Type into a suggestion box. The test tool only knows listed options, so add the new one first."""
    box = at.selectbox(key=key)
    if value not in box.options:
        box.options.append(value)
    return box.set_value(value)


def cards(at):
    return {m.label: m.value for m in at.metric}


@pytest.fixture
def online(monkeypatch):
    calls = []
    def fetch(name, records):
        def run(cities, **kw):
            calls.append(name)
            return records
        return run
    hours = [rec(source="open_meteo", data_type="forecast", location_id="c", metric=m, unit=u, value=v,
                 observed_at=ago(hours=-h), retrieved_at=ago(minutes=1))
             for h in range(1, 72) for m, u, v in (("temperature", "°C", 22), ("wind_speed", "km/h", 9),
                                                   ("precipitation_1h", "mm", 0.5))]
    monkeypatch.setattr(metar, "fetch", fetch("metar", [rec(), rec(t=ago(hours=30), value=20)]))
    monkeypatch.setattr(open_meteo, "fetch", fetch("open_meteo", hours))
    return calls


def test_overview_shows_live_value(online):
    at = show()
    assert at.title[0].value == "Bengaluru" and cards(at)["Temperature"] == "26 °C"


def test_apis_are_called_once_however_often_the_page_redraws(online):
    for _ in range(3):
        show()
    assert sorted(online) == ["metar", "open_meteo"]


def test_offline_shows_saved_value_with_real_age():
    store.save([rec(t=ago(hours=5))])
    at = show()
    assert "did not answer" in at.warning[0].value
    assert cards(at)["Temperature"] == "26 °C"
    assert any("Stale" in m.value for m in at.markdown)
    assert any("5 h" in c.value for c in at.caption)


def test_offline_and_empty_does_not_crash():
    assert set(cards(show()).values()) == {"No data"}
    assert show("views/weather.py").info


def test_failed_source_is_not_retried_straight_away(monkeypatch):
    tries = []
    def broken():
        tries.append(1)
        raise RuntimeError("down")
    for _ in range(3):
        assert live.cached("x", timedelta(minutes=5), broken) == (None, True)
    assert len(tries) == 1


def test_last_good_answer_survives_a_failure():
    assert live.cached("x", timedelta(0), lambda: "good") == ("good", False)
    assert live.cached("x", timedelta(0), lambda: 1 / 0) == ("good", True)


def test_station_card_uses_middle_of_recent_trusted_stations(online):
    store.save([pm("A", 10), pm("B", 30), pm("C", 50), pm("D", 950), pm("E", 500, t=ago(hours=30))])
    assert cards(show())["PM2.5"] == "30 µg/m³"


def test_city_without_stations_says_so(online):
    store.save([pm("A", 10)])
    at = show(city="Salem")
    assert at.title[0].value == "Salem" and cards(at)["PM2.5"] == "No data"
    assert any("No station within 25 km" in c.value for c in at.caption)


def test_history_is_read_from_github(monkeypatch):
    buf = io.BytesIO()
    store.to_frame([pm("Remote", 44)]).to_parquet(buf)
    today = f"/current/{datetime.now(timezone.utc).date()}.parquet"
    def get(url, **kw):
        ok = url.endswith(today)
        return SimpleNamespace(status_code=200 if ok else 404, content=buf.getvalue(),
                               raise_for_status=lambda: None)
    monkeypatch.setattr(http.session, "get", get)
    df, failed = live.history()
    assert df["value"].tolist() == [44] and not failed


def test_weather_page(online):
    at = show("views/weather.py")
    heads = " ".join(m.value for m in at.markdown)
    assert all(x in heads for x in ("Day by day", "Temperature", "Rain forecast")) and cards(at)["Rain, next 24 hours"] == "12.0 mm"


def test_cities_page(online):
    at = show("views/cities.py")
    assert cards(at)["Cities covered"] == "6" and len(at.dataframe[0].value) == 6


def test_whole_app_with_bar_and_notices(online):
    at = show(city="Delhi")
    assert at.title[0].value == "Delhi" and at.selectbox(key="city").value == "Delhi"
