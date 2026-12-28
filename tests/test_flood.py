"""The flood map: scoring, reasons, rain and the page."""
from datetime import timedelta

import pandas as pd
import pytest

from nexora import flood, places, store
from nexora.config import load_cities
from tests.test_app import ago, cards, choose, rec, show

CITIES = [c.id for c in load_cities()]
NOW = pd.Timestamp.now("UTC")


def rain(mm, hours=30):
    return [rec(source="open_meteo", data_type="forecast", location_id="c", metric="precipitation_1h", unit="mm",
                value=mm, observed_at=NOW + timedelta(hours=h), retrieved_at=ago(minutes=2)) for h in range(1, hours)]


@pytest.mark.parametrize("city", CITIES)
def test_every_city_has_a_complete_ranked_map(city):
    df, meta = flood.areas(city), flood.info(city)
    assert len(df) == meta["cells"] > 300 and df["cell"].is_unique
    assert df["score"].between(0, 100).all() and df["reported"].sum() == meta.get("points_inside", 0)
    ranks = df[[c for c in df if c.startswith("rank_")]].mean(axis=1)
    assert ranks.corr(df["score"], method="spearman") > 0.999
    c = next(c for c in load_cities() if c.id == city)
    assert flood.at(city, c.latitude, c.longitude) is not None


@pytest.mark.parametrize("city,lat,lon", [
    ("bengaluru", 12.935, 77.624), ("chennai", 13.041, 80.234), ("salem", 11.673, 78.139), ("salem", 11.655, 78.18),
    ("mumbai", 19.055, 72.84), ("delhi", 28.632, 77.219), ("hyderabad", 17.445, 78.377)])
def test_well_known_neighbourhoods_are_on_the_map(city, lat, lon):
    assert flood.at(city, lat, lon) is not None


def test_only_a_map_that_beat_chance_is_called_checked():
    assert [c for c in CITIES if flood.checked(c)] == ["bengaluru"]
    assert "no better than chance" in flood.trust("chennai") and "Not tested" in flood.trust("delhi")
    assert any("Tides" in g for g in flood.gaps("mumbai")) and any("Tides" in g for g in flood.gaps("chennai"))
    assert not any("Tides" in g for g in flood.gaps("delhi"))


def test_rain_scales_the_score():
    s = pd.Series([100, 50])
    assert flood.with_rain(s, 0).tolist() == [0, 0]
    assert flood.with_rain(s, 64.5).tolist() == flood.with_rain(s, 200).tolist() == [100, 50]


def test_rain_counts_only_the_next_24_hours():
    mm, hours = flood.rain_ahead(store.to_frame(rain(2)), NOW)
    assert (mm, hours) == (48, 24)


def test_finding_the_area_of_a_point():
    r = flood.areas("bengaluru").iloc[100]
    assert flood.at("bengaluru", r["lat"], r["lon"]).cell == r["cell"]
    assert flood.at("bengaluru", 13.08, 80.27) is None


def test_flood_page_with_rain_and_a_place(monkeypatch):
    store.save(rain(1))
    r = flood.areas("bengaluru").sort_values("score").iloc[-1]
    monkeypatch.setattr(places, "search", lambda t, c: ([places.Place("Somewhere", "Somewhere", r["lat"], r["lon"])], False))
    at = show("views/flood.py")
    assert cards(at)["Rain forecast, next 24 hours"] == "24.0 mm"
    choose(at, "flood-text-bengaluru", "somewhere")
    at.button[0].click().run()
    assert not at.exception and any("Somewhere: 100 out of 100" in m.value for m in at.markdown)


@pytest.mark.parametrize("city", [c.name for c in load_cities()])
def test_flood_page_offline_in_every_city(city):
    at = show("views/flood.py", city=city)
    assert cards(at)["Rain forecast, next 24 hours"] == "No data" and city in at.title[0].value
    if city == "Bengaluru":
        assert "Checked" in at.success[0].value
    else:
        assert "Experimental" in at.warning[0].value and not at.success
