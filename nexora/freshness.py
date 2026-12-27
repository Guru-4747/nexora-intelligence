"""Badge rules. Age always comes from observed_at: a fresh download of an old
reading is still an old reading."""
from datetime import datetime, timedelta, timezone

# How often each source normally publishes a new value.
INTERVAL = {
    "metar": timedelta(minutes=60),
    "open_meteo": timedelta(minutes=60),
    "openaq": timedelta(minutes=60),
    "openaq_hours": timedelta(minutes=60),
}


def badge(source: str, observed_at: datetime | None, now: datetime | None = None) -> str:
    if observed_at is None:
        return "Unavailable"
    age = (now or datetime.now(timezone.utc)) - observed_at
    if age <= INTERVAL[source] * 1.5:
        return "Live"
    return "Delayed" if age <= INTERVAL[source] * 4 else "Stale"


def age_text(observed_at: datetime, now: datetime | None = None) -> str:
    minutes = max(0, int(((now or datetime.now(timezone.utc)) - observed_at).total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60} min ago"
    return f"{minutes // 1440} days ago"
