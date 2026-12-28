"""Match neighbourhood names and landmarks to the flood map's areas.

    python scripts/build_places.py FOLDER_WITH_PLACES_DATA [city ...]

Writes maps/<city>_places.json: a name and landmark list per area, the landmarks to draw,
and every place name for the suggestions people see while typing.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import h3

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nexora.config import load_cities  # noqa: E402
from nexora.sources.openaq import distance_km  # noqa: E402

RES = 8
RANK = {"town": 0, "suburb": 0, "quarter": 1, "neighbourhood": 1, "village": 1, "locality": 2, "hamlet": 2}


def kind(t: dict) -> str | None:
    if t.get("amenity") == "hospital":
        return "hospital"
    if t.get("amenity") in ("school", "college"):
        return "school"
    if t.get("railway") in ("station", "halt"):
        return "station"
    if "highway" in t and t.get("tunnel") == "yes":
        return "underpass"
    if t.get("place") in RANK:
        return "place"
    return None


def build(folder: Path, city) -> None:
    cells = {f["id"] for f in json.loads((ROOT / f"maps/{city.id}_flood.geojson").read_text(encoding="utf-8"))["features"]}
    found, names = defaultdict(list), []
    for e in json.loads((folder / f"{city.id}.json").read_text(encoding="utf-8")):
        t, at = e.get("tags", {}), e.get("center", e)
        k = kind(t)
        if not k or "lat" not in at:
            continue
        name = " ".join((t.get("name:en") or t.get("name") or "").split())[:60]
        lat, lon = at["lat"], at["lon"]
        if k == "place":
            names.append((RANK[t["place"]], name, lat, lon))
            continue
        cell = h3.latlng_to_cell(lat, lon, RES)
        if cell not in cells:
            continue
        # The same hospital or station is often drawn twice, and a dual road has two tunnels.
        near = 0.15 if k == "underpass" else 0.6
        if any(o[0] == k and (k == "underpass" or o[1].lower() == name.lower())
               and distance_km(lat, lon, o[2], o[3]) < near for c in h3.grid_disk(cell, 1) for o in found[c]):
            continue
        found[cell].append((k, name, round(lat, 5), round(lon, 5)))
    areas, marks = {}, []
    for c in sorted(cells):
        lat, lon = h3.cell_to_latlng(c)
        ranked = sorted((distance_km(lat, lon, y, x) + 0.25 * r, distance_km(lat, lon, y, x), n)
                        for r, n, y, x in names if abs(y - lat) < 0.04 and abs(x - lon) < 0.04)
        label = "" if not ranked else ranked[0][2] if ranked[0][1] <= 0.7 else f"Near {ranked[0][2]}"
        here = found.get(c, [])
        areas[c] = {"name": label, "hospitals": [o[1] for o in here if o[0] == "hospital"],
                    "stations": [o[1] for o in here if o[0] == "station"],
                    "schools": sum(o[0] == "school" for o in here), "underpasses": sum(o[0] == "underpass" for o in here)}
        marks += [list(o) for o in here if o[0] != "school"]
    lats, lons = zip(*(h3.cell_to_latlng(c) for c in cells))
    inside = sorted((r, n, round(y, 5), round(x, 5)) for r, n, y, x in names
                    if len(n) > 2 and min(lats) - 0.02 < y < max(lats) + 0.02 and min(lons) - 0.02 < x < max(lons) + 0.02)
    listed, big = {}, [p for p in inside if p[0] == 0]
    for r, n, y, x in inside:
        same = [v for k, v in listed.items() if k == n or k.startswith(n + ", ")]
        if any(distance_km(y, x, v[0], v[1]) < 1.5 for v in same):
            continue
        if same:   # another place with this name: say which one by its nearest suburb
            near = min((distance_km(y, x, b[2], b[3]), b[1]) for b in big if b[1] != n)[1]
            n = f"{n}, {near}"
        listed.setdefault(n, (y, x))
    (ROOT / f"maps/{city.id}_places.json").write_text(
        json.dumps({"areas": areas, "marks": marks, "names": [[n, *v] for n, v in listed.items()]}, ensure_ascii=False, separators=(",", ":")))
    print(city.name, len(areas), "areas,", sum(not a["name"] for a in areas.values()), "without a name,",
          len(marks), "landmarks", {k: sum(m[0] == k for m in marks) for k in ("hospital", "station", "underpass")})


if __name__ == "__main__":
    for one in load_cities():
        if not sys.argv[2:] or one.id in sys.argv[2:]:
            build(Path(sys.argv[1]), one)
