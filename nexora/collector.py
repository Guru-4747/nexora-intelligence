"""Fetch every source, check the values, save them.

    python -m nexora.collector               one run
    python -m nexora.collector --every 60    keep running, every 60 minutes
"""
import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone

from nexora import store
from nexora.config import data_dir, load_cities, openaq_key
from nexora.sources import metar, open_meteo, openaq

log = logging.getLogger("nexora")
SOURCES = {"metar": metar.fetch, "open_meteo": open_meteo.fetch, "openaq": openaq.fetch,
           "openaq_hours": openaq.fetch_hours}


def check_setup() -> None:
    """Stop early with a clear message if history could not be saved."""
    try:
        import pyarrow.parquet  # noqa: F401
    except ImportError as e:
        sys.exit(f"pyarrow does not load in this Python, so nothing can be saved.\n"
                 f"Python: {sys.executable}\nReason: {e}\n"
                 "Create a separate environment as shown in README.md, then try again.")


def run(names=None) -> dict:
    """Run each source on its own, so one failure never stops the others."""
    cities = load_cities()
    path = data_dir() / "status.json"
    status = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    results = {}
    for name in names or SOURCES:
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = {"last_run": started, "last_success": status.get(name, {}).get("last_success")}
        if name.startswith("openaq") and not openaq_key():
            entry |= {"state": "skipped", "detail": "OPENAQ_API_KEY is not set"}
        else:
            try:
                records = SOURCES[name](cities)
                added = store.save(records)
                entry |= {"state": "ok", "last_success": started,
                          "detail": f"{len(records)} values fetched, {added} new"}
            except Exception as e:
                log.debug("%s failed", name, exc_info=True)
                entry |= {"state": "failed", "detail": str(e)[:300]}
        log.info("%-10s %-8s %s", name, entry["state"], entry["detail"])
        results[name] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status | results, indent=2) + "\n", encoding="utf-8")
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=int, metavar="MINUTES", help="repeat (at least 15)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    check_setup()
    while True:
        results = run()
        cov = store.coverage()
        if len(cov):
            print("\nLast 24 hours\n" + cov.to_string(index=False) + "\n")
        if not args.every:
            tried = [r["state"] for r in results.values() if r["state"] != "skipped"]
            return 0 if "ok" in tried else 1
        time.sleep(max(15, args.every) * 60)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
