"""TomTom speeds: nothing stored, the key never shown, and hidden without a key."""
import pytest

from nexora import http, roads, traffic
from nexora.config import data_dir, load_cities
from tests.test_app import cards, show

SECRET = "SECRET-KEY-123"


class Answer:
    def __init__(self, data=None, code=200):
        self.data, self.status_code = data, code

    def json(self):
        return self.data


def flow(url, params, timeout):
    assert params["key"] == SECRET
    if "copyrights" in url:
        return Answer({"copyrightsCaption": "©1992 - 2026 TomTom."})
    lat, lon = map(float, params["point"].split(","))
    return Answer({"flowSegmentData": {"currentSpeed": 12, "freeFlowSpeed": 30, "confidence": 0.9, "roadClosure": False,
                                       "coordinates": {"coordinate": [{"latitude": lat, "longitude": lon}, {"latitude": lat + 0.01, "longitude": lon}]}}})


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setenv("TOMTOM_API_KEY", SECRET)
    monkeypatch.setattr(http.session, "get", flow)


@pytest.mark.parametrize("city", load_cities(), ids=lambda c: c.id)
def test_ten_roads_spread_over_each_city(city):
    s = traffic.spots(city)
    assert len(s) == 10 and len({x[0] for x in s}) == 10
    assert min(roads.distance(a[1:], b[1:]) for a in s for b in s if a is not b) > 1200


def test_hidden_without_a_key(monkeypatch):
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    assert "Live speeds" not in show("views/roads.py", city="Bengaluru").radio(key="roads-mode").options


def test_page_asks_only_when_pressed_and_stores_no_speeds(ready):
    at = show("views/roads.py", city="Bengaluru")
    at.radio(key="roads-mode").set_value("Live speeds").run()
    assert not at.exception and traffic.used() == 0 and not at.metric
    at.button(key="roads-speeds").click().run()
    assert not at.exception and cards(at)["Speed compared with empty roads"] == "40%" and traffic.used() == 10
    assert any("TomTom" in c.value for c in at.caption)
    kept = [p for p in data_dir().rglob("*") if p.is_file()]
    assert [p.name for p in kept if "tomtom" in p.name] == ["tomtom_requests.json"]
    assert "speed" not in (data_dir() / "tomtom_requests.json").read_text(encoding="utf-8").lower()
    at.run()
    assert not at.metric and traffic.used() == 10   # a redraw neither keeps the old answer nor asks again


def test_errors_never_show_the_key(ready, monkeypatch):
    def broken(url, params, timeout):
        raise ConnectionError(f"{url}?key={params['key']}")
    monkeypatch.setattr(http.session, "get", broken)
    with pytest.raises(traffic.TrafficError) as e:
        traffic.speeds(load_cities()[0])
    assert SECRET not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__
    monkeypatch.setattr(http.session, "get", lambda *a, **k: Answer(code=403))
    with pytest.raises(traffic.TrafficError, match="refused the key"):
        traffic.speeds(load_cities()[0])


def test_stops_before_the_free_limit(ready, monkeypatch):
    monkeypatch.setattr(traffic, "LIMIT", 15)
    traffic.speeds(load_cities()[0])
    with pytest.raises(traffic.TrafficError, match="used up"):
        traffic.speeds(load_cities()[0])
    assert traffic.used() == 10
