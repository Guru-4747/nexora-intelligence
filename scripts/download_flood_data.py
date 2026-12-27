"""Raw material for the flood susceptibility maps, one folder per city.

    pip install rasterio && python scripts/download_flood_data.py OUTPUT_FOLDER [city ...]

dem.npz        Copernicus GLO-30 surface heights, 30 m
osm.json       lakes, rivers, drains and the coast from OpenStreetMap
areas.json     administrative areas that contain the city centre, or are named after its corporation
bbmp_2020.pdf  (Bengaluru) BBMP list of flood-vulnerable points, published by Citizen Matters
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402
from nexora.config import load_cities  # noqa: E402

POINTS = "https://citizenmatters.in/wp-content/uploads/2020/06/SWD-Vul-lat-long-details-18.5.2020-1.pdf"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
HALF = {"delhi": 0.42, "mumbai": 0.28, "hyderabad": 0.32, "chennai": 0.28, "bengaluru": 0.28, "salem": 0.15}


def box(city) -> tuple[float, float, float, float]:
    h = HALF[city.id]
    return city.longitude - h, city.latitude - h, city.longitude + h, city.latitude + h


def heights(city, out: Path) -> None:
    import rasterio
    from rasterio.errors import RasterioIOError
    from rasterio.merge import merge
    west, south, east, north = box(city)
    tiles = []
    for lat in range(math.floor(south), math.floor(north) + 1):
        for lon in range(math.floor(west), math.floor(east) + 1):
            name = f"Copernicus_DSM_COG_10_N{lat:02d}_00_E{lon:03d}_00_DEM"
            try:
                tiles.append(rasterio.open(f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"))
            except RasterioIOError:
                print("no tile (sea)", name)
    z, t = merge(tiles, bounds=(west, south, east, north), nodata=0)
    z = z[0].astype("float32")
    np.savez_compressed(out / "dem.npz", z=z, west=t.c, north=t.f, dx=t.a, dy=-t.e)
    print("heights", z.shape, float(z.min()), float(z.max()))


def overpass(query: str) -> list:
    for attempt in range(6):
        try:
            r = http.session.post(OVERPASS[attempt % 2], data={"data": query}, timeout=300)
            if r.ok:
                return r.json()["elements"]
            print("overpass", r.status_code)
        except http.requests.RequestException as e:
            print("overpass", type(e).__name__)
        time.sleep(30)
    raise RuntimeError("Overpass did not answer")


def water(city, out: Path) -> None:
    west, south, east, north = box(city)
    b = f"({south},{west},{north},{east})"
    data = overpass(f"""[out:json][timeout:240];
(way["natural"="water"]{b}; relation["natural"="water"]{b}; way["natural"="coastline"]{b};
 way["waterway"~"^(river|stream|drain|canal)$"]{b};); out geom;""")
    (out / "osm.json").write_text(json.dumps(data))
    count = {}
    for e in data:
        k = e.get("tags", {}).get("waterway") or e.get("tags", {}).get("natural")
        count[k] = count.get(k, 0) + 1
    print("osm", count)


def areas(city, out: Path) -> None:
    west, south, east, north = box(city)
    data = overpass(f"""[out:json][timeout:240];
is_in({city.latitude},{city.longitude})->.a;
(relation(pivot.a)["boundary"="administrative"]["admin_level"~"^([4-9]|10)$"];
 relation["boundary"]["name"~"Corporation|NCT"]({south},{west},{north},{east});
 relation["boundary"]["name:en"~"Corporation|NCT"]({south},{west},{north},{east}););
out tags bb;""")
    print("areas")
    keep = []
    for e in data:
        t, bb = e["tags"], e.get("bounds", {})
        size = (bb.get("maxlat", 0) - bb.get("minlat", 0)) * 111
        print(f"  {e['id']} level {t.get('admin_level')} {t.get('name:en') or t.get('name')} | {size:.0f} km tall")
        if size < 130:
            keep.append(e["id"])
    time.sleep(5)
    full = overpass(f"[out:json][timeout:240];relation(id:{','.join(map(str, keep))});out geom;") if keep else []
    (out / "areas.json").write_text(json.dumps(full))


if __name__ == "__main__":
    wanted = sys.argv[2:]
    for c in load_cities():
        if wanted and c.id not in wanted:
            continue
        folder = Path(sys.argv[1]) / c.id
        folder.mkdir(parents=True, exist_ok=True)
        print("==", c.name, flush=True)
        for step in (heights, water, areas):
            step(c, folder)
            time.sleep(5)
        if c.id == "bengaluru":
            r = http.session.get(POINTS, timeout=60)
            r.raise_for_status()
            (folder / "bbmp_2020.pdf").write_bytes(r.content)
