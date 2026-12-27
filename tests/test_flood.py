"""The flood map: scoring, reasons, rain and the page."""
from datetime import timedelta

import pandas as pd

from nexora import flood, places, store
from tests.test_app import ago, cards, rec, show

NOW = pd.Timestamp.now("UTC")


def rain(mm, hours=30):
    return [rec(source="open_meteo", data_type="forecast", location_id="c", metric="precipitation_1h", unit="mm",
                value=mm, observed_at=NOW + timedelta(hours=h), retrieved_at=ago(minutes=2)) for h in range(1, hours)]


def test_map_is_complete_and_ranked():
    df = flood.areas()
    assert len(df) == flood.info()["cells"] > 900 and df["cell"].is_unique
    assert df["score"].between(0, 100).all() and df["reported"].sum() == flood.info()["points_inside"]


def test_map_is_better_than_chance_on_the_recorded_check():
    s = flood.info()["score"]
    assert s["auc_95"][0] > 0.5 and s["points_in_top_fifth"] > 0.3


def test_higher_factors_give_higher_scores():
    df = flood.areas()
    ranks = df[[c for c in df if c.startswith("rank_")]].mean(axis=1)
    assert ranks.corr(df["score"], method="spearman") > 0.999


def test_rain_scales_the_score():
    s = pd.Series([100, 50])
    assert flood.with_rain(s, 0).tolist() == [0, 0]
    assert flood.with_rain(s, 64.5).tolist() == flood.with_rain(s, 200).tolist() == [100, 50]


def test_rain_counts_only_the_next_24_hours():
    mm, hours = flood.rain_ahead(store.to_frame(rain(2)), NOW)
    assert (mm, hours) == (48, 24)


def test_finding_the_area_of_a_point():
    r = flood.areas().iloc[100]
    assert flood.at(r["lat"], r["lon"]).cell == r["cell"]
    assert flood.at(13.08, 80.27) is None


def test_flood_page_with_rain_and_a_place(monkeypatch):
    store.save(rain(1))
    r = flood.areas().sort_values("score").iloc[-1]
    monkeypatch.setattr(places, "search", lambda t, c: ([places.Place("Somewhere", "Somewhere", r["lat"], r["lon"])], False))
    at = show("views/flood.py")
    assert cards(at)["Rain forecast, next 24 hours"] == "24.0 mm"
    at.text_input[0].set_value("somewhere")
    at.button[0].click().run()
    assert not at.exception and any("Somewhere: 100 out of 100" in m.value for m in at.markdown)


def test_flood_page_offline_and_other_city():
    assert cards(show("views/flood.py"))["Rain forecast, next 24 hours"] == "No data"
    assert "Bengaluru only" in show("views/flood.py", city="Delhi").info[0].value
