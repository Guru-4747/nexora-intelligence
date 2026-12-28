"""Says whether the TomTom key works. Prints no speeds and no key, because this repo's logs are public
and TomTom's results may not be stored."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nexora import traffic  # noqa: E402
from nexora.config import load_cities  # noqa: E402

if not traffic.key():
    sys.exit("TOMTOM_API_KEY is not set.")
bad = False
for city in load_cities():
    try:
        found = traffic.speeds(city)
        fine = all(0 <= s.now <= 200 and 0 < s.usual <= 200 and len(s.path) > 1 for s in found)
        print(f"{city.name}: {len(found)} of 10 roads answered, {'all complete' if fine else 'SOME INCOMPLETE'}")
        bad |= not found or not fine
    except traffic.TrafficError as e:
        print(f"{city.name}: {e}")
        bad = True
        break
if not bad:
    print("Copyright line:", "received" if "TomTom" in traffic.credit() else "MISSING")
sys.exit(bad)
