"""Answers a question from the app's own data.

The words are fixed sentences filled with values from nexora/tools.py. No AI model writes them. As a second lock,
every number in an answer must also be in the facts behind it, or the answer is held back and only the facts show.
"""
import logging
import re
from dataclasses import dataclass, field

from nexora import gemini, library, places, tools, typed
from nexora import traffic as tomtom
from nexora.ask import CITY_IDS, Question, Scenario, cities_in, read
from nexora.config import City, load_cities
from nexora.scenario import settings

log = logging.getLogger("nexora")
PAGES = {"overview": ("views/overview.py", "City Overview"), "place": ("views/place.py", "Find a place"), "air": ("views/air.py", "Air quality"),
         "weather": ("views/weather.py", "Weather"), "flood": ("views/flood.py", "Flood map"), "lab": ("views/scenario.py", "Scenario Lab"),
         "roads": ("views/roads.py", "Routes and closures"), "model": ("views/model.py", "ML forecast")}
EXAMPLES = ["Is it going to rain in Chennai tomorrow?", "How is the air in Connaught Place?", "What if Bellandur gets 80 mm of rain?",
            "Which city is hottest right now?"]
CAN = ("I can answer about weather, air quality, flood-prone areas, what-ifs, routes and safety advice for Bengaluru, Chennai, Salem, "
       "Mumbai, Delhi and Hyderabad.")


@dataclass
class Answer:
    question: Question
    title: str
    lines: list[str] = field(default_factory=list)
    facts: list[tools.Fact] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)
    page: str = ""
    refused: bool = False
    held: bool = False      # a number had no source, so the sentences were dropped
    said: list[str] = field(default_factory=list)   # fixed text with its own numbers, such as advice and phone numbers


def ask(text: str, city: str, last: Question | None = None, may_use_gemini: bool = True) -> Question:
    """Rules first. Gemini only reads what the rules could not, and only if there is a key."""
    q = read(text, city, last)
    return (gemini.read(q.text, city) or q) if q.kind == "unknown" and may_use_gemini else q


def reply(text: str, city: str, last: Question | None = None, may_use_gemini: bool = True) -> Answer:
    """The whole way from a typed question to an answer. A fault becomes a plain message, never a crash."""
    q = ask(text, city, last, may_use_gemini)
    try:
        return answer(q)
    except Exception:
        log.exception("Could not answer a %s question", q.kind)
        return Answer(q, "Something went wrong while I looked that up.", ["Please try again in a minute."], refused=True)


def answer(q: Question) -> Answer:
    city, notes = tools.city_of(q.city), list(q.notes)
    place = None
    if q.place and q.kind in ("now", "forecast", "flood", "scenario", "advice"):
        place, problem = _find(q.place, city)
        if problem:
            return Answer(q, problem, [CAN] if "couldn't find" in problem else [], refused=True)
    a = WRITERS[q.kind](q, city, place)
    a.limits = list(dict.fromkeys([*notes, *a.limits]))
    return check(a)


def _find(text: str, city: City):
    found, failed = places.search(text, city)
    if found:
        return found[0], ""
    if failed:
        return None, "The place search did not answer. Try again in two minutes."
    return None, f"I couldn't find \"{text}\" in or near {city.name}."


# The number check -------------------------------------------------------------------------------------------------

def _numbers(text: str) -> set[str]:
    """Numbers as written, with 05 and 5.0 both counted as 5. The 2.5 in PM2.5 and the like are names."""
    text = re.sub(r"PM2\.5|PM10|NO2|km²", " ", text)
    return {f"{float(n):g}" for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def check(a: Answer) -> Answer:
    known = _numbers(" ".join([a.question.text, *a.said, *(f"{f.name} {f.value} {f.source} {f.when}" for f in a.facts)]))
    loose = _numbers(" ".join([a.title, *a.lines])) - known
    if loose:
        log.error("Held back an answer: %s not in the facts", loose)
        a.title, a.lines, a.held = "I held this answer back", ["A number in it did not match its source. These are the values I looked up."], True
    return a


# Writers, one for each kind of question ---------------------------------------------------------------------------

def _heat_word(c: float) -> str:
    return "hot" if c >= 35 else "warm" if c >= 28 else "mild" if c >= 20 else "cool"


def now(q: Question, city: City, place) -> Answer:
    where = place.name if place else city.name
    if q.topic == "air":
        return _air_now(q, city, place)
    f = tools.current_weather(city, place)
    v = f.v
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="place" if place else "overview")
    if not f.facts:
        a.title = f"I have no weather reading for {where} right now."
        return a
    old = " That is an old reading." if v.get("stale") else ""
    rain = v.get("precipitation_15min_text") if "precipitation_15min" in v else None
    if q.topic == "rain":
        if rain is not None:
            a.title = f"Rain is likely falling at {where}: {rain} in the last 15 minutes." if v["precipitation_15min"] > 0 else f"It is probably dry at {where} right now."
            a.said.append("15")
        elif "rain_reported" in v:
            a.title = f"It is raining at {city.airport_name}." if v["rain_reported"] else f"No rain is falling at {city.airport_name}."
            a.limits.append("Other parts of the city can be different.")
        else:
            a.title = f"I have no rain report for {where} right now."
    elif q.topic in ("humidity", "wind"):
        key = "humidity" if q.topic == "humidity" else "wind_speed"
        a.title = f"{'Humidity' if q.topic == 'humidity' else 'Wind'} at {v['where']}: {v[f'{key}_text']}." if key in v else f"I have no reading of that for {where}."
    elif "temperature" in v:
        a.title = f"It is {v['temperature_text']} and {_heat_word(v['temperature'])} {'at' if place else 'in'} {where}."
        rest = [f"humidity {v['humidity_text']}" if "humidity" in v else "", f"wind {v['wind_speed_text']}" if "wind_speed" in v else ""]
        a.lines.append("With " + " and ".join(r for r in rest if r) + "." if any(rest) else "")
    else:
        a.title = f"I have no temperature reading for {where} right now."
    if old:
        a.lines.append(old.strip())
    if q.topic == "everything":
        air = tools.current_air(city, place)
        a.facts += air.facts
        a.limits += air.limits
        if "aqi" in air.v:
            a.lines.append(f"The air is **{air.v['category'].lower()}**, with an AQI of {air.v['aqi']} over the last 24 hours.")
            a.said.append("24")
        elif "pm25" in air.v:
            a.lines.append(f"PM2.5 is {air.v['pm25_text']}.")
        if place:
            wet = tools.flood_place(city, place)
            a.facts += wet.facts
            if "score" in wet.v:
                a.lines.append(f"Its flood score is {wet.v['score_text']}, {wet.v['band']} for {city.name}.")
                a.limits += wet.limits[:1]
    a.lines = [x for x in a.lines if x]
    return a


def _air_now(q: Question, city: City, place) -> Answer:
    f = tools.current_air(city, place)
    v, where = f.v, place.name if place else city.name
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="place" if place else "air")
    near = "near " if place else "in "
    if "aqi" in v:
        a.title = f"The air {near}{where} is {v['category'].lower()}: AQI {v['aqi']} over the last 24 hours."
        a.said.append("24")
        if "pm25" in v:
            a.lines.append(f"The newest single PM2.5 reading is {v['pm25_text']}." if place else f"PM2.5 now is {v['pm25_text']}.")
    elif "pm25" in v:
        a.title = f"PM2.5 {near}{where} is {v['pm25_text']}."
    elif f.facts:
        a.title = f"I have only partial air readings {near}{where}."
    else:
        a.title = f"I have no air-quality readings for {where}."
        return a
    if "worst" in v and re.search(r"\b(worst|highest|most|which|where)\b", q.text, re.I):
        a.lines.append(f"The highest reading is {v['worst_text']} at {v['worst']}.")
    return a


def forecast(q: Question, city: City, place) -> Answer:
    if q.topic == "air":
        return _air_later(q, city, place)
    f = tools.weather_ahead(city, q.when, q.amount, place)
    v = f.v
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="place" if place else "weather")
    if "max" not in v:
        a.refused = True
        if v.get("until"):
            a.title, a.said = "That is further ahead than my forecast goes.", [v["until"]]
            a.lines = [f"It stops at {v['until']}. I won't guess beyond that. Ask me about today or tomorrow, or check the India Meteorological Department."]
            a.links = [("India Meteorological Department", "https://mausam.imd.gov.in/")]
        else:
            a.title = "I have no forecast right now, because Open-Meteo did not answer."
        return a
    when, where = v["when"], place.name if place else city.name
    rain = v.get("rain", 0)
    wet = f"{v['rain_text']} of rain" if "rain_text" in v else "no rain figure"
    peak = f", most of it in the hour to {v['wettest']}" if v.get("wettest") else ""
    if q.topic == "rain":
        amount = "Yes, rain is forecast" if rain >= 2.5 else "A little rain is possible" if rain >= 0.1 else "No rain is forecast"
        a.title = f"{amount} in {where}."
        a.lines.append(f"{when}: {wet}{peak}.")
        if "chance_text" in v:
            a.lines.append(f"At the airport, our model's highest hourly chance of rain is {v['chance_text']}.")
    elif q.topic == "wind" and "wind_text" in v:
        a.title = f"{when}, wind in {where} should peak at {v['wind_text']}."
    else:
        a.title = f"{when}, {where} should be between {v['min_text']} and {v['max_text']}."
        if q.topic == "everything":
            a.lines.append((f"Expect {wet}{peak}." if rain >= 0.1 else "No rain is forecast.") + (f" Wind should peak at {v['wind_text']}." if "wind_text" in v else ""))
        if "model_text" in v:
            a.lines.append(f"At the airport, our own model says {v['model_text']} at most.")
        if q.topic == "heat":
            a.lines.insert(0, "Whether that is a heatwave is for the India Meteorological Department to declare.")
            a.links = [("India Meteorological Department", "https://mausam.imd.gov.in/")]
    if q.topic in ("everything", "temperature") and re.search(r"umbrella", q.text, re.I):
        a.title = ("Take an umbrella. " if rain >= 0.5 else "You probably won't need an umbrella. ") + a.title
    return a


def _air_later(q: Question, city: City, place) -> Answer:
    f = tools.air_ahead(city, place)
    v = f.v
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="place" if place else "air")
    where = f"near {place.name}" if place else f"in {city.name}"
    if q.when == "day" and q.amount > 1 or q.when == "hours" and q.amount > 30:
        a.title, a.refused = "My air forecast only reaches about 24 hours ahead.", True
        a.said.append("24")
        if "pm24" in v:
            a.lines.append(f"PM2.5 {where} in about 24 hours: {v['pm24_text']}.")
        return a
    if not f.facts:
        a.title, a.refused = f"I can't forecast the air {where} right now.", True
        return a
    first, second = v.get("pm6_text"), v.get("pm24_text")
    a.title = f"In about {'24' if second else '6'} hours, PM2.5 {where} should be about {second or first}."
    if first and second:
        a.lines.append(f"In about 6 hours: {first}.")
    a.lines.append(f"In testing, this forecast missed by {v['miss']} on average.")
    return a


def compare(q: Question, city: City, place) -> Answer:
    named = cities_in(q.text)
    f = tools.compare(q.topic, named if len(named) > 1 else list(CITY_IDS))
    rows = [r for r in f.v["rows"] if r[1] is not None]
    a = Answer(q, "", facts=f.facts, page="overview")
    if not rows:
        a.title = "I have no readings to compare right now."
        return a
    later = q.when != "now"
    if q.topic == "rain":
        wet = [r[0] for r in rows if r[1]]
        a.title = f"Rain is falling at the airport in {' and '.join(wet)}." if wet else "No rain is falling at any of these airports."
        a.limits.append("From airport reports only. Other parts of a city can be different.")
    else:
        low = re.search(r"\b(cold\w*|cool\w*|clean\w*|least|lowest|best|calm\w*|dri\w*)\b", q.text, re.I)
        best = rows[-1] if low else rows[0]
        word = {"air": "lowest" if low else "highest", "humidity": "lowest" if low else "highest", "wind": "calmest" if low else "windiest"}.get(q.topic, "coolest" if low else "hottest")
        same = [r for r in rows if r[2] == best[2]]
        if q.topic in ("air", "humidity"):
            a.title = f"{' and '.join(r[0] for r in same)} {'have' if len(same) > 1 else 'has'} the {word} {f.v['metric']} right now, at {best[2]}."
        else:
            a.title = f"{' and '.join(r[0] for r in same)} {'are' if len(same) > 1 else 'is'} the {word} right now, at {best[2]}."
        a.lines.append("; ".join(f"{n} {t}" for n, _, t in f.v["rows"]) + ".")
    a.limits.append("PM2.5 is the middle station in each city, not an AQI." if q.topic == "air" else "Measured at each city's airport.")
    if later:
        a.limits.append("I compare cities as they are now. Ask about one city at a time for a forecast.")
    return a


def flood(q: Question, city: City, place) -> Answer:
    f = tools.flood_place(city, place) if place else tools.flood_top(city)
    v = f.v
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="flood")
    predicts = re.search(r"\b(will|going to|gonna|likely|chance|tomorrow|tonight|today|now|is it)\b", q.text, re.I)
    if place:
        if "score" not in v:
            a.title = f"I have no flood score for {place.name}."
            return a
        a.title = f"{place.name} scores {v['score_text']} for how easily water could collect, {v['band']} for {city.name}."
        a.lines += _reasons(v["why"])
        if "listed_text" in v:
            a.lines.append(f"The city has listed {v['listed_text']} flood point{'s' if v['listed_text'] != '1' else ''} there.")
    else:
        a.title = f"These parts of {city.name} rank highest for how easily water could collect."
        a.said.append("100")
        a.lines.append(", ".join(f"**{n}** ({s.split()[0]})" for n, s in v["top"]) + ". Scores are out of 100.")
    if predicts:
        w = tools.weather_ahead(city, q.when if q.when != "now" else "hours", q.amount if q.when != "now" else 24, place)
        if "rain_text" in w.v:
            a.facts += [x for x in w.facts if x.name.startswith("Rain ")]
            a.lines.append(f"{w.v['when']}, {w.v['rain_text']} of rain is forecast.")
        a.lines.append("**I can't say whether it will flood.** This app has no live readings of street water, and the score ranks land, not days.")
    return a


def _reasons(why: list[str]) -> list[str]:
    return [f"What pushes its score up: {'; '.join(why)}."] if why else []


def what_if(q: Question, city: City, place) -> Answer:
    s = q.what_if
    if q.reach is not None:
        top = tools.hottest(city, int(s.values["days"]))
        if top is None:
            return Answer(q, "There is no temperature forecast right now, so I can't work that out.", refused=True, page="lab")
        t = typed.Typed(kind="heat", values={"days": s.values["days"]}, reach=q.reach)
        s = Scenario(kind="heat", values=typed.settle(t, settings()["heat"]["sliders"], top))
        q = q.model_copy(update={"what_if": s, "reach": None, "notes": [*q.notes, *t.notes]})
    f = tools.run_scenario(city, s.kind, s.values, place)
    a = Answer(q, "", facts=f.facts, limits=[*q.notes, *f.limits], page="lab", said=[describe(s)])
    pairs = f.v["pairs"]
    if not pairs:
        a.title, a.refused = "I can't run that one right now.", True
        return a
    where = place.name if place else city.name
    a.title = f"Simulated for {where}: {describe(s)}."
    name, before, after = pairs[0]
    a.lines.append(f"{name}: **{after}** instead of {before}.")
    if s.kind == "rain" and "score" in f.v:
        a.lines.append(f"The flood score at {place.name} goes from {pairs[1][1]} to **{pairs[1][2]}** out of 100.")
        a.said.append("100")
        a.lines += _reasons(f.v["why"])
    elif s.kind == "rain":
        a.lines.append("The number of areas scoring over 60 " + (f"goes from {pairs[1][1]} to **{pairs[1][2]}**." if pairs[1][1] != pairs[1][2]
                                                                 else f"stays at {pairs[1][1]}."))
    elif s.kind == "heat":
        a.lines.append(f"It would feel like **{pairs[1][2]}** at most, instead of {pairs[1][1]}. That is the \"{f.v['levels'][1].lower()}\" level.")
    elif len(pairs) > 1:
        a.lines.append(f"{pairs[1][0]}: **{pairs[1][2]}** instead of {pairs[1][1]}.")
    if s.kind == "rain":
        a.lines.append("This ranks land. It does not say whether a street would flood, or how deep.")
    return a


def describe(s: Scenario) -> str:
    v = s.values
    if s.kind == "rain":
        hours = f"over the next {v['hours']:g} hours"
        if v["percent"] == -100:
            return f"{v['extra_mm']:g} mm of rain {hours}, in place of the forecast" if v["extra_mm"] else f"no rain {hours}"
        parts = ([f"forecast rain {v['percent']:+g}%"] if v["percent"] else []) + ([f"{v['extra_mm']:g} mm extra"] if v["extra_mm"] else [])
        return f"{' and '.join(parts) or 'no change in rain'} {hours}"
    if s.kind == "heat":
        return f"{v['degrees']:g} °C hotter for {v['days']:g} day{'s' if v['days'] != 1 else ''}"
    if s.kind == "pollution":
        return f"PM2.5 {v['percent']:+g}%"
    return f"wind {v['wind_percent']:+g}%" + (f" and {v['rain_mm']:g} mm of extra rain a day" if v["rain_mm"] else "")


def route(q: Question, city: City, _) -> Answer:
    if len(cities_in(q.text)) > 1:
        return Answer(q, "I only have routes inside one city, not between cities.", page="roads", refused=True)
    ends = []
    for name in (q.place, q.end):
        p, problem = _find(name, city)
        if problem:
            return Answer(q, problem, ["I can only find routes inside one of the six cities."], refused=True, page="roads")
        ends.append(p)
    f = tools.route(city, *ends)
    a = Answer(q, "", facts=f.facts, limits=f.limits, page="roads")
    if "time" not in f.v:
        a.title, a.refused = f"I found no way from {ends[0].name} to {ends[1].name}.", True
        return a
    a.title = f"{ends[0].name} to {ends[1].name} is about {f.v['time']}, {f.v['km']}."
    if f.v["via"]:
        a.lines.append("Mostly on " + ", then ".join(f.v["via"]) + ".")
    return a


def closure(q: Question, city: City, _) -> Answer:
    return Answer(q, "I don't know which roads are shut right now.",
                  ["No free live source covers closures. I can show the way round if you tell me which road to shut: open **Routes and closures** and type it there."],
                  page="roads", refused=True)


def traffic(q: Question, city: City, _) -> Answer:
    if tomtom.key():
        return Answer(q, "Live speeds are one press away.", ["Open **Routes and closures**, choose **Live speeds** and press **Get speeds now**."], page="roads")
    return Answer(q, "I can't see live traffic here.",
                  ["TomTom's free plan is only for its owner's own testing, so the public app has no live speeds. I can still give a route with times at normal speeds."],
                  page="roads", refused=True)


def advice(q: Question, city: City, place) -> Answer:
    topic = {"rain": "flood", "temperature": "heat", "humidity": "heat", "everything": "", "wind": "cyclone"}.get(q.topic, q.topic)
    found = library.search(q.text, topic, city.id, 5)
    grap = re.search(r"\bgrap\b", q.text, re.I)
    if grap:   # the plan's own stages, and only one of them if it was named
        found = [p for p in library.passages() if "GRAP" in p.source]
        if stage := re.search(r"\bstage\s*(\d|iv|i{1,3})\b", q.text, re.I):
            n = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}.get(stage[1].lower(), stage[1])
            found = [p for p in found if p.when in ("What it means", f"Stage {n}")]
    a = Answer(q, "", said=[p.say for p in found], links=list(dict.fromkeys((p.source, p.url) for p in found)))
    a.title = {"flood": "What official guidance says about floods and heavy rain", "heat": "What official guidance says about heat",
               "air": "What official guidance says about bad air", "cold": "What official guidance says about cold waves",
               "lightning": "What official guidance says about lightning", "cyclone": "What official guidance says about cyclones"}.get(topic, "What official guidance says")
    if topic == "air":
        f = tools.current_air(city, place)
        a.facts, a.limits, a.page = f.facts, f.limits, "air"
        if "aqi" in f.v:
            a.lines.append(f"The air {'near ' + place.name if place else 'in ' + city.name} is **{f.v['category'].lower()}** now, AQI {f.v['aqi']}.")
    a.lines += [f"**{p.when}:** {p.say}" for p in found]
    if grap:
        a.title = "What Delhi's pollution plan, GRAP, says"
        a.lines.append("I don't know which stage is in force now. The commission's own site says.")
        a.links.append(("Commission for Air Quality Management", "https://caqm.nic.in/"))
    if topic == "heat":
        a.page = "weather"
    if topic in ("air", "heat"):
        a.limits.append("I can't judge your own health. If you feel unwell, or have a lung or heart condition, ask a doctor.")
    a.limits.append("Published official advice, in our own words.")
    return a


def emergency(q: Question, city: City, _) -> Answer:
    lines = _phones(city)
    found = [p for p in library.search("flood water electricity power higher ground", "flood") if p.when == "During"][:4] if q.topic == "flood" else []
    a = Answer(q, "Call 112 now.", said=["112", *lines, *(p.say for p in found)])
    a.lines = [*lines[1:], *(p.say for p in found)] if q.topic == "flood" else \
        ["Say you have trouble breathing or chest pain, and where you are. Don't wait to see if it passes."]
    a.links = [*_phone_links(city), *dict.fromkeys((p.source, p.url) for p in found)] if q.topic == "flood" else []
    a.limits = ["I can't send help, and nobody reads this chat."]
    return a


def _phones(city: City) -> list[str]:
    return [f"**{h['number']}** {h['name']}" for h in library.helplines(city.id)]


def _phone_links(city: City) -> list[tuple[str, str]]:
    return list(dict.fromkeys((h["source"], h["url"]) for h in library.helplines(city.id) if "url" in h))


def helpline(q: Question, city: City, _) -> Answer:
    lines = _phones(city)
    return Answer(q, f"Numbers for {city.name}", lines, said=lines, links=_phone_links(city),
                  limits=[f"Checked against public sources on {library.checked()}. Numbers can change. If one fails, call 112."])


def coverage(q: Question, city: City, _) -> Answer:
    f = tools.coverage(city)
    v = f.v
    a = Answer(q, "", facts=f.facts, page="overview")
    a.title = f"{city.name} has {v['stations_text']} PM2.5 station{'s' if v['stations'] != 1 else ''} reporting." if v["stations"] else \
        f"No PM2.5 station in {city.name} is reporting."
    if "airport_text" in v:
        a.lines.append(f"The newest airport weather report is from {v['airport_text']}" + (f", and the newest PM2.5 reading is from {v['air_text']}." if "air_text" in v else "."))
    a.lines.append(f"The flood map here is **{v['flood'].lower()}**.")
    a.lines.append("Weather comes from airport reports and Open-Meteo, air quality from OpenAQ, and places and roads from OpenStreetMap. I cover six cities: "
                   + ", ".join(c.name for c in load_cities()) + ".")
    if v["down"]:
        a.limits.append("At least one source is not answering right now, so some values are saved ones.")
    return a


def accuracy(q: Question, city: City, _) -> Answer:
    f = tools.accuracy(city)
    v = f.v
    a = Answer(q, f"The temperature model misses by {v['temp']} on average in {city.name}.", facts=f.facts, limits=f.limits, page="model")
    a.lines.append(f"The plain forecast it corrects misses by {v['raw']}.")
    if "air24" in v:
        a.lines.append(f"The PM2.5 model misses by {v['air6']} about 6 hours ahead and {v['air24']} about 24 hours ahead, at one station.")
    a.lines.append("These come from months of data the models had never seen.")
    return a


def other_city(q: Question, city: City, _) -> Answer:
    return Answer(q, f"I don't cover {q.other}.", [CAN, "I won't guess for other places."], refused=True)


def past(q: Question, city: City, _) -> Answer:
    return Answer(q, "I can't look up past dates.", [f"The Weather page shows {city.name}'s last seven days of airport temperatures. I answer about now, the next few days and what-ifs."],
                  page="weather", refused=True)


def greeting(q: Question, city: City, _) -> Answer:
    return Answer(q, "Hello. Ask me about one of the six cities.", [CAN, "Try: " + " ".join(f"\"{e}\"" for e in EXAMPLES[:3])], said=EXAMPLES)


def unknown(q: Question, city: City, _) -> Answer:
    return Answer(q, "I can't answer that one.", [CAN, "Try: " + " ".join(f"\"{e}\"" for e in EXAMPLES[:3])], said=EXAMPLES, refused=True)


WRITERS = {"now": now, "forecast": forecast, "compare": compare, "flood": flood, "scenario": what_if, "route": route, "closure": closure,
           "traffic": traffic, "coverage": coverage, "accuracy": accuracy, "advice": advice, "emergency": emergency, "helpline": helpline,
           "other_city": other_city, "past": past, "greeting": greeting, "unknown": unknown}
