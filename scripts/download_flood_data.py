"""Raw material for the Bengaluru flood susceptibility map.

    pip install rasterio && python scripts/download_flood_data.py OUTPUT_FOLDER

dem.npz        Copernicus GLO-30 surface heights, 30 m
bbmp_2020.pdf  BBMP list of flood-vulnerable points, May 2020, published by Citizen Matters
osm.json       lakes, rivers and drains from OpenStreetMap
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import http  # noqa: E402

WEST, SOUTH, EAST, NORTH = 77.35, 12.75, 77.90, 13.25
POINTS = "https://citizenmatters.in/wp-content/uploads/2020/06/SWD-Vul-lat-long-details-18.5.2020-1.pdf"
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


def bbmp_points(out: Path) -> None:
    r = http.session.get(POINTS, timeout=60)
    print("BBMP list", r.status_code, r.headers.get("content-type"), len(r.content))
    r.raise_for_status()
    (out / "bbmp_2020.pdf").write_bytes(r.content)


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
    for step in (heights, bbmp_points, osm):
        step(folder)
