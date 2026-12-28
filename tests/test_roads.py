"""Road closures: valid detours, honest messages, and typed closures."""
import numpy as np
import pytest

from nexora import places, roads
from nexora.config import load_cities
from tests.test_app import cards, show

SPOTS = {"bengaluru": ("Outer Ring Road", 12.930, 77.678), "chennai": ("Anna Salai", 13.06, 80.255),
         "salem": ("Omalur Main Road", 11.68, 78.13), "mumbai": ("Western Express Highway", 19.115, 72.856),
         "delhi": ("Mathura Road", 28.565, 77.262), "hyderabad": ("Sardar Patel Road", 17.4447, 78.4664)}


@pytest.mark.parametrize("city", SPOTS)
def test_a_detour_is_drivable_and_avoids_the_closure(city):
    name, lat, lon = SPOTS[city]
    net, shut = roads.network(city), roads.close(city, roads.find_road(city, name, lat, lon), lat, lon)
    assert shut.ways and not shut.problem and len(shut.lost) <= shut.tested and min(shut.lost) > 0
    closed = set(shut.closed.tolist())
    for w in shut.ways:
        assert closed & set(w.before.edges.tolist()) and not closed & set(w.after.edges.tolist())
        assert w.after.seconds > w.before.seconds
        assert np.allclose(w.before.path[[0, -1]], w.after.path[[0, -1]], atol=2e-5)
        for r in (w.before, w.after):
            jumps = np.hypot(*(np.diff(r.path, axis=0) * [1, np.cos(np.radians(lat))]).T) * 111195
            assert jumps.sum() == pytest.approx(r.metres, rel=0.06)
            node = None   # every stretch starts where the last one ended, and one-way roads are never driven backwards
            for e in r.edges:
                a, b = int(net.a[e]), int(net.b[e])
                if node is None:
                    n2 = {int(net.a[r.edges[1]]), int(net.b[r.edges[1]])} if len(r.edges) > 1 else {b}
                    node = a if b in n2 or net.oneway[e] else b
                assert node == a or (node == b and not net.oneway[e])
                node = b if node == a else a


def test_same_closure_gives_the_same_answer_and_shutting_more_never_helps():
    ids = roads.find_road("bengaluru", "mg road", 12.975, 77.607)
    a, b = (roads.close("bengaluru", ids, 12.975, 77.607) for _ in range(2))
    assert a.lost == b.lost and np.array_equal(a.ways[0].after.path, b.ways[0].after.path)
    area = roads.close("bengaluru", ids, 12.975, 77.607, 1000, True)
    assert set(a.closed) < set(area.closed) and len(area.lost) + area.cut >= len(a.lost)


def test_no_closure_changes_nothing():
    net = roads.network("salem")
    s, e = net.nearest_node(11.673, 78.139), net.nearest_node(11.655, 78.18)
    assert net.route(net.graph(), s, e).seconds == net.route(net.graph(np.array([], int)), s, e).seconds


@pytest.mark.parametrize("text,road,place,start,end,city,metres,everything", [
    ("close Outer Ring Road near Bellandur for 2 km", "Outer Ring Road", "Bellandur", "", "", None, 2000, False),
    ("MG Road blocked, from Majestic to Indiranagar", "MG Road", "", "Majestic", "Indiranagar", None, None, False),
    ("what if ORR is closed in Marathahalli bangalore", "ORR", "Marathahalli", "", "", "bengaluru", None, False),
    ("Old Madras Road closed near KR Puram", "Old Madras Road", "KR Puram", "", "", None, None, False),
    ("Bellandur is flooded, all roads shut for 1 km", "Bellandur", "", "", "", None, 1000, True)])
def test_reads_typed_closures(text, road, place, start, end, city, metres, everything):
    a = roads.read(text)
    assert (a.road, a.place, a.start, a.end, a.city, a.metres, a.everything) == (road, place, start, end, city, metres, everything)


def test_short_names_and_spelling():
    names = roads.network("bengaluru").names
    assert "Outer Ring Road" in [names[i] for i in roads.find_road("bengaluru", "ORR")]
    assert "Outer Ring Road" in [names[i] for i in roads.find_road("bengaluru", "outer rng road")]
    assert roads.find_road("bengaluru", "zzqq road xx") == [] and roads.find_road("hyderabad", "sp road") == []


@pytest.fixture
def finds(monkeypatch):
    def search(text, city):
        if "nowhere" in text:
            return []
        lat, lon = SPOTS[city.id][1:]
        return [places.Place(text, text, lat + (0.03 if text == "A" else -0.03 if text == "B" else 0), lon)]
    monkeypatch.setattr(places, "_nominatim", search)
    monkeypatch.setattr(places, "_photon", search)


@pytest.mark.parametrize("city", [c.name for c in load_cities()])
def test_page_in_every_city(finds, city):
    at = show("views/roads.py", city=city)
    assert "Journeys affected" in cards(at) and cards(at)["Usual way"]


def test_page_reads_typed_closures_and_trips(finds):
    at = show("views/roads.py", city="Salem")
    at.text_input(key="roads-text").set_value("close Outer Ring Road near Bellandur bangalore for 2 km, from A to B")
    at.button[0].click().run()
    assert not at.exception and at.title[0].value == "Bengaluru road closures"
    assert at.slider(key="roads-length").value == 2000 and at.text_input(key="roads-from-bengaluru").value == "A"
    assert "Outer Ring Road" in at.subheader[0].value


def test_page_explains_unknown_roads_and_places(finds):
    at = show("views/roads.py", city="Bengaluru")
    at.text_input(key="roads-road-bengaluru").set_value("zzqq xx").run()
    assert "nearest main road" in at.warning[0].value
    at.text_input(key="roads-place-bengaluru").set_value("nowhere").run()
    assert "Nothing called" in at.warning[0].value and not at.exception
