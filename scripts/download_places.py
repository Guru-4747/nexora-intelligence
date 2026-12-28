"""Neighbourhood names and landmarks from OpenStreetMap, one JSON file per city.

    python scripts/download_places.py OUTPUT_FOLDER [city ...]

scripts/build_places.py matches them to the flood map's areas.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora.config import load_cities  # noqa: E402
from scripts.download_flood_data import box, overpass  # noqa: E402

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for city in load_cities():
        if sys.argv[2:] and city.id not in sys.argv[2:]:
            continue
        west, south, east, north = box(city)
        b = f"({south},{west},{north},{east})"
        data = overpass(f"""[out:json][timeout:280];
(node["place"~"^(suburb|neighbourhood|quarter|locality|town|village|hamlet)$"]["name"]{b};
 nwr["amenity"="hospital"]["name"]{b};
 nwr["amenity"~"^(school|college)$"]["name"]{b};
 nwr["railway"~"^(station|halt)$"]["name"]{b};
 way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential)(_link)?$"]["tunnel"="yes"]{b};
 way["highway"~"^(motorway|trunk|primary)$"]["name"]{b};
); out tags center;""")
        (out / f"{city.id}.json").write_text(json.dumps(data))
        print(city.name, len(data), flush=True)
        time.sleep(8)
