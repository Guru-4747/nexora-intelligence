"""Save one real answer from each API, cut short, for the parser tests: python scripts/save_responses.py FOLDER"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexora.config import load_cities, openaq_key  # noqa: E402
from nexora.http import get_json  # noqa: E402
from nexora.sources import open_meteo, openaq  # noqa: E402

out, cities, now = Path(sys.argv[1]), load_cities(), datetime.now(timezone.utc)
out.mkdir(parents=True, exist_ok=True)


def keep(name, data):
    (out / f"{name}.json").write_text(json.dumps({"saved_at": now.isoformat(timespec="seconds"), "answer": data}, ensure_ascii=False, indent=1))
    print(name, "saved")


keep("open_meteo", get_json(open_meteo.URL, {
    "latitude": ",".join(str(c.latitude) for c in cities), "longitude": ",".join(str(c.longitude) for c in cities),
    "current": ",".join(open_meteo.CURRENT), "hourly": ",".join(open_meteo.HOURLY), "forecast_days": 1, "timezone": "UTC"}))
head = {"X-API-Key": openaq_key()}
delhi = next(c for c in cities if c.id == "delhi")
places = get_json(f"{openaq.URL}/locations", {"bbox": openaq.bbox(delhi), "limit": 1000}, head)
station = openaq.active_stations(places, delhi, now)[0]
others = [s for s in places["results"] if s["id"] != station["id"]][:4]
keep("openaq_locations", {**places, "results": [station, *others]})
keep("openaq_latest", get_json(f"{openaq.URL}/locations/{station['id']}/latest", {"limit": 100}, head))
pm = next(x for x in station["sensors"] if x["parameter"]["name"] == "pm25")
keep("openaq_hours", get_json(f"{openaq.URL}/sensors/{pm['id']}/hours", {
    "datetime_from": (now - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": 100}, head))
