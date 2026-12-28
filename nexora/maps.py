"""The detailed map every page uses: streets, shops and landmarks, with our values on top.

nexora/map.html draws it with MapLibre and OpenFreeMap (free, no key, OpenStreetMap data).
"""
import json
from functools import lru_cache

import pandas as pd
import streamlit as st

from nexora import aqi, flood
from nexora.config import ROOT
from nexora.sources.openaq import distance_km

VERSION = "5.24.2"
SRI = "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF"
SOURCES = [f"https://{host}/maplibre-gl@{VERSION}/dist/maplibre-gl" for host in ("cdn.jsdelivr.net/npm", "unpkg.com")]
STYLE = "https://tiles.openfreemap.org/styles/liberty"
RAMP = ["#2f7bff", "#29b6e8", "#ffe08a", "#ffb02e", "#ff7a2f", "#ff3b3b"]   # flood score, low to high, on the dark map
PAPER = ["#b6d5f8", "#84b9f3", "#519ced", "#2370cd", "#1757ac", "#0e3d7e"]  # the same steps for the printed report
# The colours India's AQI is usually shown in. The number is always on the dot too.
AQI_COLORS = {"Good": "#009a50", "Satisfactory": "#92d050", "Moderate": "#ffe600", "Poor": "#ff9900",
              "Very poor": "#e0261b", "Severe": "#8f0d0d"}
PM_STEPS = [30, 60, 90, 120, 250]
LAND = [("#ff5a52", "Hospital"), ("#3b8bff", "Station"), ("#a6b3cc", "Underpass")]
SCORE_LEGEND = [(RAMP[0], "Score 0 to 20"), (RAMP[2], "Around 40"), (RAMP[3], "Around 60"), (RAMP[5], "Highest, to 100")]


@lru_cache
def places(city_id: str) -> dict:
    return json.loads((ROOT / f"maps/{city_id}_places.json").read_text(encoding="utf-8"))


@lru_cache
def names(city_id: str) -> frozenset:
    """Neighbourhood names that label this city's areas."""
    return frozenset(a["name"].removeprefix("Near ") for a in places(city_id)["areas"].values() if a["name"])


def area_name(city_id: str, cell: str) -> str:
    return places(city_id)["areas"][cell]["name"] or "Unnamed area"


def _some(names: list[str], most: int = 4) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def landmarks(city_id: str, cell: str) -> list[str]:
    """What OpenStreetMap shows inside one area."""
    p, out = places(city_id)["areas"][cell], []
    if p["hospitals"]:
        out.append(f"Hospitals and clinics: {_some(p['hospitals'])}")
    if p["stations"]:
        out.append(f"Stations: {_some(p['stations'])}")
    if p["schools"]:
        out.append(_count(p["schools"], "school or college", "schools and colleges"))
    if p["underpasses"]:
        out.append(_count(p["underpasses"], "underpass or tunnel", "underpasses or tunnels"))
    return out


@lru_cache
def _areas(city_id: str) -> list[dict]:
    rings = {f["id"]: f["geometry"]["coordinates"][0] for f in flood.shapes(city_id)["features"]}
    by, out = flood.info(city_id)["list"], []
    for r in flood.areas(city_id).itertuples():
        lines = [f"Flood score: {r.score} of 100 ({flood.band(r.score).lower()})"]
        why = flood.reasons(r)
        if why:
            lines.append("Why: " + "; ".join(why))
        if r.reported:
            lines.append(f"{by['by']} listed {_count(r.reported, 'flood point', 'flood points')} here in {by['year']}")
        out.append({"id": r.cell, "n": area_name(city_id, r.cell), "s": r.score, "c": rings[r.cell],
                    "l": lines + landmarks(city_id, r.cell)})
    return out


def top_areas(city_id: str, most: int = 10) -> pd.DataFrame:
    """The highest-scoring areas, one per name."""
    df = flood.areas(city_id)
    df["order"] = df[[c for c in df if c.startswith("rank_")]].mean(axis=1)
    df["name"] = [area_name(city_id, c) for c in df["cell"]]
    df["plain"] = df["name"].str.removeprefix("Near ")
    return df.sort_values(["score", "order"], ascending=False).drop_duplicates("plain").head(most).reset_index(drop=True)


def pm_color(value: float) -> tuple[str, str]:
    """The PM2.5 steps are the ones India's AQI uses, so they take its colours."""
    i = sum(value > s for s in PM_STEPS)
    return list(AQI_COLORS.values())[i], "#191919" if 1 <= i <= 3 else "#ffffff"


def aqi_look(value: float) -> dict:
    name = aqi.category(value)
    return {"text": str(round(value)), "color": AQI_COLORS[name],
            "ink": "#191919" if name in ("Satisfactory", "Moderate", "Poor") else "#ffffff"}


def pm_look(value: float) -> dict:
    color, ink = pm_color(value)
    return {"text": str(round(value)), "color": color, "ink": ink}


def point(lat: float, lon: float, name: str, kind: str, lines: list[str], look: dict, before: dict | None = None, tag: str = "", anchor: str = "center") -> dict:
    return {"tag": tag, "anchor": anchor, "lat": float(lat), "lon": float(lon), "name": name, "kind": kind, "lines": lines, **look, "before": before}


def html(city, *, points=(), shown=None, listed=None, pins=None, place=None, play=None, legend=(),
         reach=False, lines=(), cars=(), note="", ends=(), split=False, whole=False, key="map") -> str:
    """shown: a score per flood area to colour the map with. pins: areas to number. play: values by the hour.
    reach: with a place, also show the nearest station. lines: routes to draw. cars: dots that drive along them.
    ends: places to mark A and B. split: with play, today and the scenario side by side.
    whole: start with the whole city in view."""
    rings = _areas(city.id)
    lats, lons = [y for a in rings for _, y in a["c"]], [x for a in rings for x, _ in a["c"]]
    box = [min(lons), min(lats), max(lons), max(lats)]
    data = {"id": f"{key}:{city.id}:{place.name if place else ''}", "style": STYLE, "box": box, "ramp": RAMP,
            "center": [city.longitude, city.latitude], "zoom": 10.5, "points": list(points),
            "marks": places(city.id)["marks"], "names": places(city.id)["names"], "legend": [*legend, *LAND], "play": play}
    # Every map gets the areas, so a click anywhere can explain the spot. Only some shade them.
    data["shade"], data["split"] = shown is not None, bool(split and play)
    data["areas"] = [{k: a[k] for k in ("n", "s", "c", "l")} | {"v": int(v)}
                     for a, v in zip(rings, shown if shown is not None else [0] * len(rings))]
    if listed is not None:
        data["listed"] = listed[["lat", "lon"]].round(5).values.tolist()
        data["listedName"] = f"Flood point listed by {flood.info(city.id)['list']['by']}"
    if pins is not None:
        data["pins"] = [{"lat": r.lat, "lon": r.lon, "name": r.name} for r in pins.itertuples(index=False)]
    if ends:
        data["pins"] = [{"lat": p.latitude, "lon": p.longitude, "name": p.name, "tag": t} for t, p in zip("AB", ends)]
    if place:
        data["place"] = {"lat": place.latitude, "lon": place.longitude, "name": place.name, "detail": place.detail}
        data["center"], data["zoom"] = [place.longitude, place.latitude], 15
        if reach and points:  # zoom out far enough to show the nearest station too
            near = min(points, key=lambda p: distance_km(place.latitude, place.longitude, p["lat"], p["lon"]))
            y, x = [near["lat"], place.latitude], [near["lon"], place.longitude]
            data["bounds"] = [[min(x), min(y)], [max(x), max(y)]]
    elif lines:
        y, x = [p[0] for l in lines for p in l["path"]], [p[1] for l in lines for p in l["path"]]
        data["bounds"] = [[min(x), min(y)], [max(x), max(y)]]
    elif shown is not None or whole:
        data["bounds"] = [box[:2], box[2:]]
    elif points:
        y, x = [p["lat"] for p in points], [p["lon"] for p in points]
        data["bounds"] = [[min(x), min(y)], [max(x), max(y)]]
    if lines:
        def flip(path):
            return [[round(float(x), 5), round(float(y), 5)] for y, x in path]
        data["lines"] = [{**l, "path": flip(l["path"])} for l in lines]
        data["cars"] = [{**c, "path": flip(c["path"])} for c in cars]
        data["note"] = note
    return _page(data)


def _page(data: dict) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=float)
    # Names come from public sources, so nothing in them may end the script early.
    text = text.replace("<", "\\u003c").replace("\u2028", " ").replace("\u2029", " ")
    page = (ROOT / "nexora/map.html").read_text(encoding="utf-8")
    return page.replace("__SOURCES__", json.dumps(SOURCES)).replace("__SRI__", SRI).replace("__DATA__", text)


def show(city, height: int = 600, **kw) -> None:
    _draw(html(city, **kw), height)


def india(points: list[dict], height: int = 520) -> None:
    """The six cities on one map. Borders are left out: this is not a map of them."""
    y, x = [p["lat"] for p in points], [p["lon"] for p in points]
    _draw(_page({"id": "india", "style": STYLE, "box": [68, 6, 98, 37], "ramp": RAMP, "center": [79, 20], "zoom": 4, "points": points, "marks": None,
                 "names": [], "legend": [], "play": None, "shade": False, "areas": [], "noBorders": True,
                 "bounds": [[min(x) - 2, min(y) - 1], [max(x) + 2, max(y) + 1]]}), height)


def _draw(page: str, height: int) -> None:
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:  # older Streamlit
        import streamlit.components.v1 as components
        components.html(page, height=height)


HELP = ("Zoom in with the + button, or with ⌘ or Ctrl and scroll, to see streets, shops, schools and temples. Click any of them for its name and what we know about "
        "that area, or search inside the map. What you type there goes to Komoot's Photon.")
