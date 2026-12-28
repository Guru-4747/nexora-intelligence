"""Drivable roads from OpenStreetMap, one gzipped file per city.

    python -m scripts.download_roads OUTPUT_FOLDER [city ...]

scripts/build_roads.py turns them into the small network the app uses.
"""
import gzip
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora.config import ROOT, load_cities  # noqa: E402
from scripts.download_flood_data import overpass  # noqa: E402

KINDS = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street"
KEEP = ("highway", "name", "name:en", "ref", "oneway", "junction", "maxspeed", "access", "motor_vehicle", "tunnel", "bridge")


def area(city) -> tuple[float, float, float, float]:
    """The box around the city's flood map, with a margin so detours can leave it."""
    ring = [p for f in json.loads((ROOT / f"maps/{city.id}_flood.geojson").read_text(encoding="utf-8"))["features"]
            for p in f["geometry"]["coordinates"][0]]
    x, y = [p[0] for p in ring], [p[1] for p in ring]
    return min(y) - 0.02, min(x) - 0.02, max(y) + 0.02, max(x) + 0.02


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for city in load_cities():
        if sys.argv[2:] and city.id not in sys.argv[2:]:
            continue
        south, west, north, east = area(city)
        ways, half = {}, (west + east) / 2
        # Four tiles, because one request for a whole city is too big for the free server.
        for s, n in ((south, (south + north) / 2), ((south + north) / 2, north)):
            for w, e in ((west, half), (half, east)):
                for x in overpass(f'[out:json][timeout:280];way["highway"~"^({KINDS})(_link)?$"]({s},{w},{n},{e});out body geom qt;'):
                    ways[x["id"]] = {"id": x["id"], "t": {k: v for k, v in x["tags"].items() if k in KEEP}, "n": x["nodes"],
                                     "g": [[round(p["lat"], 6), round(p["lon"], 6)] for p in x["geometry"]]}
                time.sleep(6)
        with gzip.open(out / f"{city.id}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(list(ways.values()), f, ensure_ascii=False, separators=(",", ":"))
        print(city.name, len(ways), "roads", (out / f"{city.id}.json.gz").stat().st_size // 1000, "kB", flush=True)
