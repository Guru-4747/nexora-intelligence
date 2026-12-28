"""Turns a typed sentence into a Scenario Lab setting. Plain rules, no AI, so the same words always give the same result.

"100 mm rain in Bellandur for 6 hours", "delhi pm2.5 up 40%", "5 degrees hotter in Salem", "wind drops by half".
"""
import re
from dataclasses import dataclass, field
from difflib import get_close_matches

CITIES = {"bengaluru": "bengaluru", "bangalore": "bengaluru", "blr": "bengaluru", "chennai": "chennai", "madras": "chennai",
          "salem": "salem", "mumbai": "mumbai", "bombay": "mumbai", "new delhi": "delhi", "delhi": "delhi",
          "hyderabad": "hyderabad", "hyd": "hyderabad"}
WORDS = {"rain": "rain", "rains": "rain", "rainfall": "rain", "raining": "rain", "rainy": "rain", "shower": "rain", "showers": "rain",
         "downpour": "rain", "cloudburst": "rain", "flood": "rain", "floods": "rain", "flooding": "rain", "monsoon": "rain",
         "storm": "rain",
         "heat": "heat", "heatwave": "heat", "hot": "heat", "hotter": "heat", "warmer": "heat", "temperature": "heat",
         "degree": "heat", "degrees": "heat", "summer": "heat",
         "pollution": "pollution", "polluted": "pollution", "smog": "pollution", "aqi": "pollution", "pm25": "pollution",
         "crackers": "pollution", "firecrackers": "pollution", "dust": "pollution", "smoke": "pollution",
         "wind": "wind", "winds": "wind", "windy": "wind", "windier": "wind", "breeze": "wind", "calm": "wind", "calmer": "wind"}
# India Meteorological Department classes for rain in a day: moderate from 15.6 mm, heavy from 64.5, very heavy
# from 115.6, extremely heavy from 204.5. A typed word uses the start of its class, or a middle value below it.
RAIN_WORDS = [("extremely heavy", 205), ("extreme", 205), ("cloudburst", 205), ("very heavy", 120), ("heavy", 65),
              ("moderate", 30), ("light", 10), ("slight", 5)]
NUMBER = r"(\d+(?:\.\d+)?)"
DIGITS = {w: str(i) for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
LESS = r"\b(less|lower|drops?|fall(?:s|ing)?|falls|decreases?|reduced?|reduces|down|weaker|slower|calmer|cleaner|cooler|colder)\b"
MORE = r"\b(more|extra|additional|higher|increases?|up|rises?|stronger|faster|worse|hotter|warmer)\b"


@dataclass
class Typed:
    kind: str | None = None
    city: str | None = None
    place: str = ""
    values: dict = field(default_factory=dict)  # slider name: value
    total_mm: float | None = None   # rain that replaces the forecast, not on top of it
    reach: float | None = None      # a temperature to reach
    notes: list = field(default_factory=list)


def _percent(s: str) -> float | None:
    m = re.search(NUMBER + r"\s*(?:%|percent|per cent)", s)
    if m:
        return -float(m[1]) if re.search(LESS, s) and not re.search(MORE, s) else float(m[1])
    if re.search(r"\b(double[sd]?|twice)\b", s):
        return 100.0
    if re.search(r"\b(triple[sd]?|three times)\b", s):
        return 200.0
    if re.search(r"\b(half|halves|halved|halve)\b", s):
        return -50.0
    return None


def _place(s: str) -> str:
    """The words after in, at or near, unless they are a city or a length of time."""
    stop = r"(?=\s+(?:for|over|during|with|when|if|and|next|today|tomorrow|tonight|by|from|to|is|gets?|drops?|rises?|falls?|goes|" \
           r"the next|within|in|at|on|near|around)\b|\s+\d|[,.;?!]|$)"
    for m in re.finditer(r"\b(?:in|at|near|around)\s+(?!the next|next|\d)(?:the\s+)?([^\W\d][\w'&-]*(?:\s+[\w'&-]+)*?)" + stop, s, re.I):
        words = m[1].strip()
        for name in sorted(CITIES, key=len, reverse=True):
            words = re.sub(rf"\b{name}\b", "", words, flags=re.I).strip()
        if len(words) >= 3 and words.lower() not in WORDS and words.lower() not in ("city", "whole city", "the city", "an hour", "a day"):
            return words
    return ""


def read(text: str) -> Typed:
    raw = " ".join(text.split())[:200]
    s, out = raw.lower().replace("pm 2.5", "pm25").replace("pm2.5", "pm25"), Typed()
    s = re.sub(r"\b(" + "|".join(DIGITS) + r")\b(?=\s+(?:days?|hours?|degrees?))", lambda m: DIGITS[m[1]], s)
    for name in sorted(CITIES, key=len, reverse=True):
        if re.search(rf"\b{name}\b", s):
            out.city = CITIES[name]
            break
    out.place = _place(raw)
    rest = s.replace(out.place.lower(), " ") if out.place else s

    found = set()
    for w in re.findall(r"[a-z]+\d*", rest):
        if w in CITIES:
            continue
        near = [w] if w in WORDS else get_close_matches(w, WORDS, 1, 0.82) if len(w) >= 5 else []
        found |= {WORDS[n] for n in near}
    if re.search(NUMBER + r"\s*(mm|cm|inch|inches)\b", rest):
        found.add("rain")
    if re.search(NUMBER + r"\s*(°|deg|c\b|celsius)", rest):
        found.add("heat")
    if "wind" in found:
        out.kind = "wind"
    else:
        out.kind = next((k for k in ("rain", "heat", "pollution") if k in found), None)
    if not out.kind:
        return out

    percent = _percent(rest)
    m = re.search(NUMBER + r"\s*(mm|cm|inch|inches)\b", rest)
    mm = float(m[1]) * {"mm": 1, "cm": 10}.get(m[2], 25.4) if m else None
    level = next((v for w, v in RAIN_WORDS if w in rest), None)
    hours = re.search(NUMBER + r"\s*(?:hours?|hrs?|h)\b", rest)
    days = re.search(NUMBER + r"\s*days?\b", rest)

    if out.kind == "rain":
        if hours or days:
            want = float(hours[1]) if hours else 24 * float(days[1])
            use = next((h for h in (6, 12, 24) if want <= h), 24)
            out.values["hours"] = use
            if use != want:
                out.notes.append(f"Hours can be 6, 12 or 24, so {want:g} became {use}.")
        else:
            out.values["hours"] = 24
        if re.search(r"\b(no|zero|without)\s+rain|\brain stops\b", rest):
            out.values |= {"percent": -100, "extra_mm": 0}
        elif mm is not None and re.search(r"\b(more|extra|additional)\b", rest):
            out.values |= {"percent": 0, "extra_mm": mm}
        elif mm is not None:
            out.total_mm = mm
        elif percent is not None:
            out.values |= {"percent": percent, "extra_mm": 0}
        else:
            out.total_mm = level or 65
            out.notes.append(f"No amount was given, so this uses {out.total_mm:g} mm"
                             + (". IMD calls 64.5 mm or more in a day heavy rain." if out.total_mm == 65 else "."))
    elif out.kind == "heat":
        out.values["days"] = min(max(round(float(days[1])), 1), 3) if days else 1
        if days and float(days[1]) > 3:
            out.notes.append("The forecast covers 3 days, so this uses 3.")
        m = re.search(NUMBER + r"\s*(?:°\s*c?|deg(?:ree)?s?|c\b|celsius)", rest) or re.search(r"\b(?:by|to|reach(?:es)?|hits?)\s+" + NUMBER, rest)
        if re.search(r"\b(cooler|colder)\b", rest):
            out.notes.append("Only hotter days can be simulated for now, so this shows no change.")
            out.values["degrees"] = 0
        elif m and (float(m[1]) > 15 or re.search(r"\b(reach|reaches|hits?|to)\s+" + re.escape(m[1]), rest)):
            out.reach = float(m[1])
        elif m:
            out.values["degrees"] = float(m[1])
        else:
            out.values["degrees"] = 5
            out.notes.append("No number was given, so this uses 5 °C hotter.")
    elif out.kind == "pollution":
        if percent is None:
            percent = 50
            out.notes.append("No percentage was given, so this uses 50% more PM2.5.")
        out.values["percent"] = percent
    else:
        if percent is None:
            percent = (-80 if re.search(r"\b(no wind|calm|calmer|stops?|still)\b", rest) else 50 if re.search(MORE + r"|strong|windy", rest)
                       else 0 if mm else -50)
            out.notes.append(f"No percentage was given for the wind, so this uses {percent:+d}%.")
        out.values["wind_percent"] = percent
        out.values["rain_mm"] = mm if mm is not None else (level or 0) if "rain" in found else 0
    return out


def known_place(text: str, names) -> str:
    """The longest known neighbourhood name in the text, for "rain 100mm bellandur"."""
    s, hits = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower())} ", []
    for name in names:
        plain = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
        if len(plain) >= 4 and plain not in CITIES and plain not in WORDS and f" {plain} " in s:
            hits.append(name)
    return max(hits, key=len, default="")


def settle(t: Typed, sliders: dict, hottest: float | None = None) -> dict | None:
    """Slider values for what was typed, with notes on anything changed. None when a temperature to reach was
    typed but there is no forecast to compare it with (hottest)."""
    values, out = dict(t.values), {}
    if t.total_mm is not None:
        values |= {"percent": -100, "extra_mm": t.total_mm}
    if t.reach is not None:
        if hottest is None:
            return None
        values["degrees"] = t.reach - hottest
        if values["degrees"] < 0:
            t.notes.append(f"The forecast already reaches {hottest:.0f} °C, so nothing was added.")
    for name, value in values.items():
        s = sliders[name]
        if isinstance(s, dict):
            new = fit(value, s["min"], s["max"], s["step"])
            if not s["min"] <= value <= s["max"] and not (name == "degrees" and value < 0):
                t.notes.append(f"{value:g} is outside the slider, so this uses {new:g}.")
            value = new
        out[name] = value
    return out


def fit(value: float, low: float, high: float, step: float) -> float:
    """The nearest slider position."""
    v = min(max(value, low), high)
    v = low + round((v - low) / step) * step
    return type(step)(v)
