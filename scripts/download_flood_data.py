"""Raw material for the Bengaluru flood susceptibility map.

    pip install rasterio && python scripts/download_flood_data.py OUTPUT_FOLDER

dem.npz        Copernicus GLO-30 surface heights, 30 m
opencity/      BBMP flood points, stormwater drains and wards (OpenCity, public domain)
osm.json       lakes, rivers and drains from OpenStreetMap
"""
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402

WEST, SOUTH, EAST, NORTH = 77.35, 12.75, 77.90, 13.25
CKAN = "https://data.opencity.in/api/3/action/"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]


def heights(out: Path) -> None:
    import rasterio
    from rasterio.merge import merge
    tiles = [rasterio.open("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_"
                           f"N{lat}_00_E077_00_DEM/Copernicus_DSM_COG_10_N{lat}_00_E077_00_DEM.tif")
             for lat in (12, 13)]
    z, t = merge(tiles, bounds=(WEST, SOUTH, EAST, NORTH))
    z = z[0].astype("float32")
    np.savez_compressed(out / "dem.npz", z=z, west=t.c, north=t.f, dx=t.a, dy=-t.e)
    print("heights", z.shape, float(z.min()), float(z.max()))


def opencity(out: Path) -> None:
    folder = out / "opencity"
    folder.mkdir(exist_ok=True)
    wanted = ["flooding-locations-in-bengaluru-urban", "bengaluru-stormwater-drains-maps"]
    try:
        found = http.get_json(CKAN + "package_search", {"q": "BBMP ward boundaries map", "rows": 15}, timeout=60)
        for p in found["result"]["results"]:
            print("maybe wards:", p["name"], [(r["name"], r["format"]) for r in p["resources"]][:6])
    except Exception as e:
        print("ward search failed", e)
    for name in wanted:
        pack = http.get_json(CKAN + "package_show", {"id": name}, timeout=60)["result"]
        print(name, "|", pack.get("license_title"))
        for r in pack["resources"]:
            file = folder / (re.sub(r"\W+", "_", f"{name[:12]}_{r['name']}")[:80] + "." + r["format"].lower())
            data = http.session.get(r["url"], timeout=180)
            file.write_bytes(data.content)
            print("  ", r["name"], "|", r["format"], "|", r.get("source"), "|", len(data.content), data.status_code)
            time.sleep(1)


def osm(out: Path) -> None:
    box = f"({SOUTH},{WEST},{NORTH},{EAST})"
    query = f"""[out:json][timeout:170];
(way["natural"="water"]{box}; relation["natural"="water"]{box};
 way["waterway"~"^(river|stream|drain|canal)$"]{box};
 relation["boundary"="administrative"]["name:en"~"Bengaluru|Bangalore"]{box};
 relation["boundary"="administrative"]["name"~"Bengaluru|Bangalore|BBMP"]{box};);
out geom;"""
    for attempt in range(4):
        r = http.session.post(OVERPASS[attempt % 2], data={"data": query}, timeout=240)
        print("overpass", r.status_code, len(r.content))
        if r.ok:
            break
        time.sleep(30)
    r.raise_for_status()
    data = r.json()
    (out / "osm.json").write_text(json.dumps(data["elements"]))
    for e in data["elements"]:
        if e.get("tags", {}).get("boundary"):
            print("area:", e["type"], e["id"], e["tags"].get("name:en") or e["tags"].get("name"), e["tags"].get("admin_level"))
    print("osm", len(data["elements"]))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for step in (heights, opencity, osm):
        step(folder)
