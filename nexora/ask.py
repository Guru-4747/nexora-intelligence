"""Turns a typed question into fields the app can act on. Plain rules, no AI, so the same words give the same result.

It only decides what is being asked. It never answers: every value comes from nexora/tools.py.
"""
import re
from datetime import datetime
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from nexora import maps, roads, scenario, typed
from nexora.config import ROOT, load_cities

Kind = Literal["now", "forecast", "compare", "flood", "scenario", "route", "closure", "traffic", "coverage", "accuracy", "advice",
               "emergency", "helpline", "other_city", "past", "greeting", "unknown"]
Topic = Literal["everything", "temperature", "humidity", "wind", "rain", "air", "flood", "heat", "cold", "lightning", "cyclone"]
CITY_IDS = tuple(c.id for c in load_cities())
MOST = 300   # letters in a question


class Scenario(BaseModel):
    """One what-if, checked against the Scenario Lab's own limits."""
    kind: Literal["rain", "heat", "pollution", "wind"]
    values: dict[str, float]

    @model_validator(mode="after")
    def inside_the_limits(self):
        sliders = scenario.settings()[self.kind]["sliders"]
        if set(self.values) != set(sliders):
            raise ValueError(f"{self.kind} needs {sorted(sliders)}")
        for name, value in self.values.items():
            s = sliders[name]
            ok = s["min"] <= value <= s["max"] if isinstance(s, dict) else value in s
            if not ok:
                raise ValueError(f"{name} cannot be {value}")
        return self


class Question(BaseModel):
    text: str = Field(max_length=MOST)
    kind: Kind = "unknown"
    city: str = CITY_IDS[0]
    other: str = ""                  # a city this app does not cover
    place: str = Field("", max_length=100)
    end: str = Field("", max_length=100)          # where a route goes; place is where it starts
    topic: Topic = "everything"
    when: Literal["now", "hours", "tonight", "day"] = "now"
    amount: int = Field(24, ge=0, le=400)         # hours for "hours", days from today for "day"
    what_if: Scenario | None = None
    reach: float | None = None       # a temperature to reach, settled once the forecast is known
    notes: list[str] = []
    read_by: str = "rules"

    @field_validator("city")
    @classmethod
    def covered(cls, v):
        if v not in CITY_IDS:
            raise ValueError("not one of the six cities")
        return v


# Large or often-asked places that are not covered. Anything else is caught when the place search finds nothing.
OTHERS = """kolkata calcutta pune ahmedabad jaipur lucknow kanpur nagpur indore bhopal patna vadodara surat kochi cochin coimbatore madurai
trichy tiruchirappalli tirunelveli vellore erode tiruppur mysuru mysore mangaluru mangalore hubballi hubli belagavi visakhapatnam vizag vijayawada
guntur warangal tirupati thiruvananthapuram trivandrum kozhikode goa nashik thane gurgaon gurugram noida ghaziabad faridabad chandigarh
amritsar ludhiana dehradun shimla srinagar jammu ranchi jamshedpur raipur bhubaneswar cuttack guwahati shillong agra varanasi prayagraj
allahabad meerut jodhpur udaipur rajkot puducherry pondicherry ooty london paris tokyo beijing dubai singapore sydney karachi lahore dhaka colombo
kathmandu bangkok jakarta toronto chicago boston berlin moscow""".split() + [
    "new york", "los angeles", "san francisco", "hong kong", "abu dhabi", "navi mumbai"]
ROAD = r"(?!\s+(?:road|rd|highway|street|expressway|high road|main road))"
TOPICS = [   # the first that matches wins
    ("air", r"aqi|air|pollut\w*|pm ?2\.?5|pm ?10|no2|smog|haz[ey]|dust\w*|smok[ey]|breath\w*|mask|asthma|jog\w*|exercis\w*"),
    ("lightning", r"lightning|thunder\w*"),
    ("cyclone", r"cyclones?|hurricanes?"),
    ("flood", r"flood\w*|water ?log\w*|water logg\w*|inundat\w*|submerg\w*|low.lying|through (?:the )?water|deep\b.*\bwater|water\b.*\bdeep"),
    ("rain", r"rain\w*|umbrella|showers?|drizzl\w*|monsoon|downpour|wet"),
    ("cold", r"cold wave|coldwave"),
    ("heat", r"heat ?waves?|sunstroke|heat ?stroke"),
    ("humidity", r"humid\w*|muggy|sticky"),
    ("wind", r"wind\w*|breez\w*|gust\w*"),
    ("temperature", r"temperatures?|temp|hot|hott\w*|warm\w*|cold\w*|cool\w*|heat|degrees?|chilly"),
    ("everything", r"weather|conditions?|climate|jacket|outside|outdoors?|picnic|happening|everything|update|status|details?")]
ADVICE = (r"what (?:should|can|do|must|shall|to) (?:i|we|people|you|do)\b.*|how (?:do|can|to|should) .*(?:safe|protect|prepare|stay|avoid)\b.*|precautions?|"
          r"advice|advise|tips?|dos and don'?ts|prepar\w*|(?:wear|need|use) (?:a )?mask|safety|safe (?:to|for)|is it safe|asthma|pregnan\w*|"
          r"(?:can|should) (?:i|we|my \w+|children|kids) (?:go )?(?:jog\w*|run\w*|exercis\w*|walk\w*|play\w*|go out|stay|avoid|worry|drive|cross)\b.*|"
          r"what (?:is|counts as|does) .*(?:heat ?wave|grap)\b.*")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
FILLER = {"the morning", "morning", "evening", "the evening", "afternoon", "the afternoon", "night", "the night", "summer", "winter", "monsoon", "a flood",
          "flood", "general", "total", "my area", "my city", "my place", "this city", "the air", "home", "all", "each city", "every city",
          "all cities", "case", "advance", "detail", "short", "which city", "danger", "emergency", "future", "least", "most"}


def _has(pattern: str, s: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", s, re.I) is not None


def cities_in(text: str) -> list[str]:
    """Covered cities named in the text, in order. "Old Madras Road" is a road, not Chennai."""
    hits = {}
    for name, city in typed.CITIES.items():
        m = re.search(rf"(?<!navi )\b{name}\b{ROAD}", text, re.I)
        if m:
            hits[city] = min(hits.get(city, 999), m.start())
    return sorted(hits, key=hits.get)


def other_city(text: str) -> str:
    for name in sorted(OTHERS, key=len, reverse=True):
        m = re.search(rf"\b{name}\b{ROAD}", text, re.I)
        if m:
            return m[0].title()
    return ""


@lru_cache
def _names(city: str) -> tuple:
    everyday = yaml.safe_load((ROOT / "config/names.yaml").read_text(encoding="utf-8"))[city]
    return tuple(everyday) + tuple(maps.names(city))


def find_place(text: str, city: str, fixed: bool) -> tuple[str, str]:
    """(place, city). Looks for known neighbourhoods, in other cities too unless the city was named."""
    said = re.sub(rf"\b(?:{'|'.join(OTHERS)})\b", "", typed._place(text), flags=re.I).strip()
    if said.lower() in FILLER or any(_has(words, said) for _, words in TOPICS) or _has("cities|city|areas?|places?|india", said):
        said = ""
    for c in [city] if fixed else [city, *(c for c in CITY_IDS if c != city)]:
        name = typed.known_place(text, _names(c))
        if name:
            return (said if name.lower() in said.lower() else name), c
    return said, city


def _when(s: str, city: str) -> tuple[str, int]:
    now = datetime.now(ZoneInfo(next(c.timezone for c in load_cities() if c.id == city)))
    if m := re.search(r"\b(?:next|in|within|after)\s+(\d+)\s*(hours?|hrs?|days?|weeks?|months?|years?)\b", s):
        n, unit = int(m[1]), m[2][0]
        return ("hours", min(n * (1 if unit == "h" else 24), 400)) if unit in "hd" else ("day", 30)
    if _has("day after tomorrow", s):
        return "day", 2
    if _has(r"tomorrow|tmrw|tmw", s):
        return "day", 1
    if _has("tonight|this night", s):
        return "tonight", 0
    if _has("next (?:week|month|year|summer|winter|monsoon)|this (?:month|summer|monsoon)|20[3-9]\\d|202[7-9]", s):
        return "day", 30
    if _has("weekend", s):
        return "day", (5 - now.weekday()) % 7
    for i, day in enumerate(DAYS):
        if _has(day, s):
            return "day", (i - now.weekday()) % 7
    if _has(r"now|right now|currently|at the moment|is it (?:raining|hot|cold|windy|humid)", s):
        return "now", 0
    if _has(r"today|this (?:evening|afternoon|morning)|later|forecast|predict\w*|will|going to|gonna|umbrella|jacket|expect\w*|chances?|next", s):
        return "hours", 24
    return "now", 0


def _route(text: str) -> tuple[str, str]:
    stop = r"(?=[,.;?!]|\s+(?:by|if|when|now|today|tomorrow)\b|$)"
    if m := re.search(rf"\bfrom\s+(.+?)\s+to\s+(.+?){stop}", text, re.I):
        return m[1].strip(), m[2].strip()
    if m := re.search(rf"\b(?:to|reach)\s+(?:(?:get to|go to|reach)\s+)?(\S.*?)\s+from\s+(.+?){stop}", text, re.I):
        return m[2].strip(), re.sub(r"^(?:get|go)\s+to\s+", "", m[1], flags=re.I).strip()
    a = roads.read(text)
    return (a.start, a.end) if a.start and a.end else ("", "")


def read(text: str, city: str, last: Question | None = None) -> Question:
    """What the question asks. city: the one chosen in the sidebar. last: the question before, for "and tomorrow?"."""
    raw = " ".join(text.split())[:MOST]
    s = raw.lower()
    named = cities_in(raw)
    town = named[0] if named else city
    q = Question(text=raw, city=town)

    if _has(r"trapped|drowning|electrocuted|unconscious|can'?t breathe|cannot breathe|chest pain|collapsed|rescue (?:me|us)|help me|"
            r"(?:stuck|stranded) in .*(?:water|flood\w*|car)|water (?:is |has |keeps )?(?:entering|entered|coming in\w*|rising)|"
            r"(?:my|our) (?:house|home|street|building|car|flat|shop) (?:is|are|got|has|just)\b.*(?:flood\w*|water|fire)", s):
        return q.model_copy(update={"kind": "emergency", "city": find_place(raw, town, bool(named))[1], "topic": "air" if _has("breathe|chest", s) else "flood"})
    if _has(r"help ?lines?|(?:phone|emergency|contact|control room) numbers?|numbers? to call|who (?:do|should|can|to) (?:i |we )?(?:call|contact)|toll.free", s):
        return q.model_copy(update={"kind": "helpline"})
    if other := other_city(raw):
        return q.model_copy(update={"kind": "other_city", "other": other})

    # Safety questions come before routes: "is it safe to drive through water" is not a trip.
    topic = next((t for t, words in TOPICS if _has(words, s)), None)
    guidance = bool(topic) and _has(ADVICE, s) or _has("grap", s)
    start, end = ("", "") if guidance else _route(raw)
    asks_way = _has(r"route|way|directions?|how (?:far|long|do i get|to get|to reach|can i (?:get|reach|go))|drive|distance|travel|reach|get to|from", s)
    if start and end and asks_way and not _has("mm|cm", s):
        if len(named) > 1:   # between two cities
            return q.model_copy(update={"kind": "route", "place": start, "end": end})
        place, c = find_place(start, town, bool(named))
        if c == town and not place:
            _, c = find_place(end, town, bool(named))
        return q.model_copy(update={"kind": "route", "city": c, "place": start, "end": end})

    place, where = find_place(raw, town, bool(named))
    when, amount = _when(s, where)
    q = q.model_copy(update={"city": where, "place": place, "topic": topic or "everything", "when": when, "amount": amount})
    if where != town:
        q.notes = [f"{place} is in {next(c.name for c in load_cities() if c.id == where)}, so I looked there."]

    if _has(r"traffic|congest\w*|jams?", s):
        return q.model_copy(update={"kind": "traffic"})
    if _has(r"roads?|rd|flyover|street|highway|underpass|orr", s) and _has(r"clos\w*|shut|block\w*|detours?|diversions?|open", s):
        return q.model_copy(update={"kind": "closure"})
    if _has(r"yesterday|last (?:week|month|year|night|summer|monsoon)|(?:in|during|since) (?:19\d\d|20[01]\d|202[0-5])|ago|previous\w*|histor\w*|record", s):
        return q.model_copy(update={"kind": "past"})
    if last and last.kind not in ("unknown", "greeting", "other_city", "emergency") and not topic and re.match(r"(?:and|what about|how about|also)\b", s):
        return _follow(q, last, bool(named), place, when, amount)
    if guidance:
        # GRAP is Delhi's plan, wherever the question was asked from.
        return q.model_copy(update={"kind": "advice"} | ({"topic": "air", "city": "delhi"} if _has("grap", s) else {"topic": topic}))
    if _has(r"accura\w*|reliab\w*|trust\w*|how (?:good|sure|correct|confident)|mistakes?|errors?|wrong|which model|machine learning|ml|ai model", s):
        return q.model_copy(update={"kind": "accuracy"})
    if _has(r"how many (?:\w+ ){0,3}(?:stations?|sensors?)|coverage|(?:data )?sources?|where (?:do|does|is) .*data.*|how (?:old|fresh|recent|often)|which cities|what cities|cities (?:do|are) you\w*|do you cover", s):
        return q.model_copy(update={"kind": "coverage"})

    wants = _has(r"what if|if|suppose|supposing|imagine|simulate|simulation|scenario|assume|assuming|what happens|what would happen", s)
    amount_said = re.search(r"\d+(?:\.\d+)?\s*(?:mm|cm|inch|inches|%|percent)", s) or _has(r"doubles?|doubled|halves|halved|by half|triples?|\d+ degrees (?:hotter|warmer|more)|(?:reach\w*|hits?) \d+", s)
    t = typed.read(raw)
    if t.kind and (wants or amount_said) and (wants or not re.match(r"(?:how (?:much|many)|is|has|did|will|does)\b", s)):
        return _what_if(q, t)

    if topic and (len(named) > 1 or _has(r"which (?:city|of (?:the|these) (?:six )?cities)|(?:all|six|other) cities|(?:hottest|coldest|cleanest|wettest|windiest|(?:most|least) polluted) city|compare", s)):
        return q.model_copy(update={"kind": "compare"})
    if topic == "heat":
        return q.model_copy(update={"kind": "forecast"} | ({"when": "hours", "amount": 24} if when == "now" else {}))
    if topic in ("lightning", "cyclone", "cold"):
        return q.model_copy(update={"kind": "advice"})
    if topic == "flood":
        return q.model_copy(update={"kind": "flood"})
    if topic or ((place or named) and len(re.findall(r"\w+", raw)) <= len(place.split()) + 4):
        return q.model_copy(update={"kind": "now" if when == "now" else "forecast"})

    if last and last.kind not in ("unknown", "greeting", "other_city", "emergency") and when != "now" and len(s.split()) <= 5:
        return _follow(q, last, bool(named), place, when, amount)
    if re.match(r"(?:hi|hello|hey|namaste|vanakkam|namaskara|good (?:morning|evening|afternoon)|thanks?|thank you|who are you|what can you)\b", s):
        return q.model_copy(update={"kind": "greeting"})
    return q


def _what_if(q: Question, t: typed.Typed) -> Question:
    sliders = scenario.settings()[t.kind]["sliders"]
    q = q.model_copy(update={"kind": "scenario", "topic": {"rain": "rain", "heat": "temperature", "pollution": "air", "wind": "wind"}[t.kind]})
    # A temperature to reach needs the forecast, so nexora/tools.py settles it.
    hottest = t.reach if t.reach is not None else None
    values = {k: (v[0] if isinstance(v, list) else 0) for k, v in sliders.items()} | typed.settle(t, sliders, hottest)
    return q.model_copy(update={"what_if": Scenario(kind=t.kind, values=values), "reach": t.reach, "notes": [*q.notes, *t.notes]})


def _follow(q: Question, last: Question, named: bool, place: str, when: str, amount: int) -> Question:
    """"And tomorrow?", "what about Chennai?": the last question with the new part swapped in."""
    new = {"text": q.text, "notes": q.notes, "read_by": "rules"}
    if named or place:
        new |= {"city": q.city, "place": place}
    if when != "now":
        new |= {"when": when, "amount": amount}
        if last.kind == "now":
            new["kind"] = "forecast"
    if last.kind == "compare" and (named or place):
        new["kind"] = "now"
    return last.model_copy(update=new)
