"""What the assistant and the city report can look up. Every number they show comes from here.

Each tool returns a Found: values to build sentences from, and the facts behind them with their source and time.
"""
from dataclasses import dataclass, field
from datetime import timedelta

import pandas as pd

from nexora import aqi, flood, live, maps, places, roads, scenario, ui
from nexora.config import City, load_cities
from nexora.freshness import age_text, badge
from nexora.ml import predict, predict_air

NAMES = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2"}
FAR_KM = 5
COVERAGE = "The Air quality page explains why values can be missing."


@dataclass(frozen=True)
class Fact:
    name: str
    value: str
    kind: str       # Observed, Model estimate, Forecast, Simulated, Map score, Model test or Official
    source: str
    when: str = ""


@dataclass
class Found:
    v: dict = field(default_factory=dict)
    facts: list[Fact] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)

    def add(self, name, value, kind, source, when="") -> str:
        self.facts.append(Fact(name, value, kind, source, when))
        return value


def city_of(city_id: str) -> City:
    return next(c for c in load_cities() if c.id == city_id)


def _now() -> pd.Timestamp:
    return pd.Timestamp.now("UTC")


def _text(metric: str, value: float, unit: str) -> str:
    return ui.value_text(metric, value, unit).replace(" %", "%")


def _age(row, city: City) -> str:
    return f"{ui.clock(row['observed_at'], city)} ({age_text(row['observed_at'])}, {badge(row['source'], row['observed_at']).lower()})"


def _hours(city: City) -> pd.DataFrame:
    saved, _ = live.history("current", 5)
    return saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)]


def _far(km: float) -> str:
    return f"The nearest station is {km:.1f} km away, so the air at your place may be quite different."


# Now --------------------------------------------------------------------------------------------------------------

def current_weather(city: City, place: places.Place | None = None) -> Found:
    """Airport readings for the city, or a weather model's values at a place. Keys: temperature, humidity, wind_speed, rain."""
    out = Found()
    if place:
        table, _ = places.weather_at(place, city)
        table = table[table["data_type"] == "model_estimate"] if len(table) else table
        if len(table):
            for metric in ("temperature", "humidity", "wind_speed", "precipitation_15min"):
                rows = table[table["metric"] == metric]
                if len(rows):
                    r = rows.iloc[-1]
                    out.v[metric] = r["value"]
                    out.v[f"{metric}_text"] = out.add(f"{ui.METRIC[metric]} at {place.name}", _text(metric, r["value"], r["unit"]),
                                                      "Model estimate", "Open-Meteo", _age(r, city))
            out.v["where"] = place.name
            out.limits.append(f"The weather at {place.name} is worked out by a weather model. There is no instrument there.")
            return out
        out.limits.append(f"Open-Meteo did not answer for {place.name}, so this is the airport's reading.")
    everything, _ = live.snapshot()
    df = everything[(everything["city_id"] == city.id) & (everything["source"] == "metar")]
    for metric in ("temperature", "humidity", "wind_speed", "rain_reported"):
        rows = df[df["metric"] == metric]
        if len(rows):
            r = rows.iloc[-1]
            value = round(r["value"]) if metric in ("humidity", "wind_speed") else r["value"]
            out.v[metric] = r["value"]
            out.v[f"{metric}_text"] = out.add(ui.METRIC[metric], _text(metric, value, r["unit"]), "Observed",
                                              f"{r['location_name']} airport report" if "irport" not in r["location_name"] else f"{r['location_name']} report", _age(r, city))
            out.v["age"] = age_text(r["observed_at"])
            out.v["stale"] = badge("metar", r["observed_at"]) == "Stale"
    out.v["where"] = city.airport_name
    return out


def current_air(city: City, place: places.Place | None = None) -> Found:
    """PM2.5, PM10 and NO2 now, and India's AQI over 24 hours. For a place, the nearest stations."""
    out = Found()
    everything, _ = live.snapshot()
    df = everything[everything["city_id"] == city.id]
    for metric in NAMES:
        rows = ui.usable_stations(df, metric)
        if rows.empty:
            continue
        rows = rows[rows["unit"] == rows["unit"].mode()[0]]
        if place:
            r = places.nearest(rows, place).iloc[0]
            out.v[metric] = r["value"]
            out.v[f"{metric}_km"], out.v[f"{metric}_at"] = r["km"], r["location_name"]
            out.v[f"{metric}_text"] = out.add(f"{NAMES[metric]} at {r['location_name']}, {r['km']:.1f} km away", f"{r['value']:.0f} {r['unit']}",
                                              "Observed", "OpenAQ", _age(r, city))
        else:
            r = rows.sort_values("observed_at").iloc[(len(rows) - 1) // 2]
            out.v[metric] = rows["value"].median()
            out.v[f"{metric}_text"] = out.add(f"{NAMES[metric]}, middle of {len(rows)} stations" if len(rows) > 1 else f"{NAMES[metric]} at {r['location_name']}",
                                              f"{rows['value'].median():.0f} {r['unit']}", "Observed", "OpenAQ", "typically " + _age(r, city))
            if metric == "pm25" and len(rows) > 1:
                top = rows.loc[rows["value"].idxmax()]
                out.v["worst"], out.v["stations"] = top["location_name"], len(rows)
                out.v["worst_text"] = out.add(f"Highest PM2.5, at {top['location_name']}", f"{top['value']:.0f} {top['unit']}", "Observed", "OpenAQ", _age(top, city))
    rated = aqi.stations(_hours(city), _now()).dropna(subset=["aqi"])
    if len(rated):
        rule = "OpenAQ, with India's AQI rule"
        if place:
            r = places.nearest(rated, place).iloc[0]
            value, out.v["aqi_km"] = int(r["aqi"]), r["km"]
            name, until = f"AQI at {r['location_name']}, {r['km']:.1f} km away", r["until"]
        else:
            value, until = round(rated["aqi"].astype(float).mean()), rated["until"].median()
            name = f"AQI, average of {len(rated)} station{'s' if len(rated) > 1 else ''}"
        out.v["aqi"], out.v["category"] = value, aqi.category(value)
        out.v["aqi_text"] = out.add(name, f"{value}, {aqi.category(value)}", "Observed", rule, f"24 hours to {ui.clock(until, city)}")
        out.limits.append("This AQI uses PM2.5, PM10 and NO2 only. The official one can be higher.")
    km = [out.v[k] for k in ("pm25_km", "aqi_km") if k in out.v]
    if km and max(km) > FAR_KM:
        out.limits.append(_far(max(km)))
    if not out.facts:
        out.limits.append(f"There is no air-quality station near {city.name} in OpenAQ, so I have no readings to give." if city.id == "salem"
                          else f"No air-quality station in {city.name} has reported in the last 24 hours. {COVERAGE}")
    elif not len(rated):
        out.limits.append(f"There is no AQI right now, because no station has {aqi.MIN_HOURS} of the last 24 hours. {COVERAGE}")
    return out


# Later ------------------------------------------------------------------------------------------------------------

def span(city: City, when: str, amount: int) -> tuple[pd.Timestamp, pd.Timestamp, str]:
    """Start and end in UTC, and words for it."""
    now = _now()
    local = now.tz_convert(city.timezone)
    today = local.normalize()
    if when == "tonight":
        begin = today + pd.Timedelta(hours=18) if local.hour >= 6 else today - pd.Timedelta(hours=6)
        return max(begin.tz_convert("UTC"), now), (begin + pd.Timedelta(hours=12)).tz_convert("UTC"), "Tonight"
    if when == "day" and amount:
        begin = today + pd.Timedelta(days=amount)
        words = "Tomorrow" if amount == 1 else f"On {begin:%A}, {begin.day} {begin:%B}"
        return begin.tz_convert("UTC"), (begin + pd.Timedelta(days=1)).tz_convert("UTC"), words
    if when == "day":
        return now, (today + pd.Timedelta(days=1)).tz_convert("UTC"), "For the rest of today"
    hours = max(amount, 1)
    return now, now + pd.Timedelta(hours=hours), f"Over the next {hours} hours" if hours > 1 else "In the next hour"


def weather_ahead(city: City, when: str, amount: int, place: places.Place | None = None) -> Found:
    """Open-Meteo for the city centre or a place, and our model at the airport for the next 24 hours."""
    out = Found()
    start, end, words = span(city, when, amount)
    out.v["when"], table, where = words, None, f"{city.name} centre"
    if place:
        table, _ = places.weather_at(place, city)
        table = table[table["data_type"] == "forecast"] if len(table) else None
        if table is None or table.empty:
            table = None
            out.limits.append(f"Open-Meteo did not answer for {place.name}, so this is for {where}.")
        else:
            where = place.name
    if table is None:
        table, _ = live.forecast(city)
    out.v["where"] = where
    last = table["observed_at"].max() if len(table) else None
    d = table[(table["observed_at"] > start) & (table["observed_at"] <= end)] if len(table) else table
    by = {m: d[d["metric"] == m].set_index("observed_at")["value"] for m in ("temperature", "precipitation_1h", "wind_speed")} if len(d) else {}
    need = (end - start) / pd.Timedelta(hours=1) * 0.8
    if last is None or not by or len(by["temperature"]) < need:
        out.v["until"] = ui.clock(last, city) if last is not None else ""
        return out
    t, rain, wind = by["temperature"], by["precipitation_1h"], by["wind_speed"]
    label = words[0].lower() + words[1:]
    out.v["max"], out.v["rain"] = t.max(), float(rain.sum())
    out.v["max_text"] = out.add(f"Warmest {label}, {where}", f"{t.max():.0f} °C", "Forecast", "Open-Meteo", f"at {ui.clock(t.idxmax(), city)}")
    out.v["min_text"] = out.add(f"Coolest {label}, {where}", f"{t.min():.0f} °C", "Forecast", "Open-Meteo", f"at {ui.clock(t.idxmin(), city)}")
    if len(rain):
        out.v["wettest"] = ui.clock(rain.idxmax(), city) if rain.max() >= 0.1 else ""
        out.v["rain_text"] = out.add(f"Rain {label}, {where}", f"{rain.sum():.1f} mm", "Forecast", "Open-Meteo",
                                     f"most in the hour to {out.v['wettest']}" if out.v["wettest"] else "")
    if len(wind):
        out.v["wind_text"] = out.add(f"Strongest wind {label}, {where}", f"{wind.max():.0f} km/h", "Forecast", "Open-Meteo", f"at {ui.clock(wind.idxmax(), city)}")
    if end - start <= pd.Timedelta(hours=24) and end <= _now() + pd.Timedelta(hours=24, minutes=1):
        result, _ = predict.outlook(city)
        ahead = result.ahead if result is not None else pd.DataFrame()
        ahead = ahead[(ahead.index > start) & (ahead.index <= end)] if len(ahead) else ahead
        if len(ahead):
            out.v["chance_text"] = out.add(f"Highest hourly chance of rain {label}, {city.airport_name}", f"{ahead['rain_p'].max():.0%}", "Forecast",
                                           "NEXORA rain model", f"at {ui.clock(ahead['rain_p'].idxmax(), city)}")
            out.v["model_text"] = out.add(f"Warmest {label}, {city.airport_name}", f"{ahead['best'].max():.0f} °C", "Forecast", "NEXORA temperature model",
                                          f"at {ui.clock(ahead['best'].idxmax(), city)}")
    return out


def air_ahead(city: City, place: places.Place | None = None) -> Found:
    """Our PM2.5 model, about 6 and 24 hours from now."""
    out, meta, hours = Found(), predict_air.info(city.id), _hours(city)
    if meta is None:
        out.limits.append(f"{city.name} has no PM2.5 forecast, because it has no stations to learn from.")
        return out
    table, _ = predict_air.outlook(city, hours) if len(hours) else (pd.DataFrame(), False)
    if table.empty:
        out.limits.append("There are not enough recent station readings for a PM2.5 forecast right now.")
        return out
    if place:
        table = places.nearest(table, place)
        table = table[table["station"] == table["station"].iloc[0]]
        where = f"{table['name'].iloc[0]}, {table['km'].iloc[0]:.1f} km away"
        if table["km"].iloc[0] > FAR_KM:
            out.limits.append(_far(table["km"].iloc[0]))
    else:
        where = f"middle of {table['station'].nunique()} stations"
    for horizon, ahead in predict_air.AHEAD.items():
        rows = table[table["horizon"] == horizon]
        if len(rows):
            out.v[f"pm{ahead}"] = float(rows["best"].median())
            out.v[f"pm{ahead}_text"] = out.add(f"PM2.5 in about {ahead} hours, {where}", f"{rows['best'].median():.0f} µg/m³", "Forecast",
                                               "NEXORA PM2.5 model", f"around {ui.clock(_now() + timedelta(hours=ahead), city)}")
            out.v["miss"] = out.add(f"Usual miss of the {ahead}-hour PM2.5 forecast at one station",
                                    f"{meta['test'][str(horizon)][meta['use'][str(horizon)]]['mae']:.0f} µg/m³", "Model test", "NEXORA PM2.5 model")
    out.limits.append("The model tends to be too low when the air is at its worst.")
    return out


# Flood ------------------------------------------------------------------------------------------------------------

def flood_place(city: City, place: places.Place) -> Found:
    out, row = Found(), flood.at(city.id, place.latitude, place.longitude)
    if row is None:
        out.limits.append(f"{place.name} is outside the mapped part of {city.name}.")
        return out
    out.v |= {"score": row.score, "band": flood.band(row.score).lower(), "why": flood.reasons(row), "cell": row.cell}
    out.v["score_text"] = out.add(f"Flood score at {place.name}", f"{row.score} out of 100", "Map score", "NEXORA flood map",
                                  "Checked" if flood.checked(city.id) else "Experimental")
    for why in out.v["why"]:
        out.add("Why", why, "Map score", "Copernicus heights and OpenStreetMap")
    if row.reported:
        by = flood.info(city.id)["list"]
        out.v["listed_text"] = out.add(f"Flood points {by['by']} listed there in {by['year']}", str(row.reported), "Official", by["by"])
    out.limits += [flood.trust(city.id), *flood.gaps(city.id)[:1]]
    return out


def flood_top(city: City, most: int = 5) -> Found:
    out, top = Found(), maps.top_areas(city.id, most)
    out.v["top"] = [(r.name, out.add(r.name, f"{r.score} out of 100", "Map score", "NEXORA flood map",
                                     "Checked" if flood.checked(city.id) else "Experimental")) for r in top.itertuples()]
    out.limits += [flood.trust(city.id), *flood.gaps(city.id)[:1]]
    return out


# What-ifs ---------------------------------------------------------------------------------------------------------

def hottest(city: City, days: int) -> float | None:
    f, _ = live.forecast(city)
    f = f[(f["metric"] == "temperature") & (f["observed_at"] <= _now() + pd.Timedelta(days=days))]
    return float(f["value"].max()) if len(f) else None


def run_scenario(city: City, kind: str, values: dict, place: places.Place | None = None) -> Found:
    """The Scenario Lab's own calculations. v["pairs"]: (name, today, scenario)."""
    out, now = Found(v={"pairs": []}), _now()

    def pair(name, before, after, source, kind_now="Forecast"):
        out.add(f"{name}, today", before, kind_now, source)
        out.add(f"{name}, your scenario", after, "Simulated", source)
        out.v["pairs"].append((name, before, after))

    if kind == "rain":
        f, _ = live.forecast(city)
        hourly = f[f["metric"] == "precipitation_1h"].set_index("observed_at")["value"]
        if flood.rain_ahead(f, now)[1] < 20:
            out.limits.append("There is no complete rain forecast for the next 24 hours, so this can't be run.")
            return out
        mm = [float(scenario.rain_hours(hourly, now, p, extra, int(values["hours"])).sum())
              for p, extra in ((0, 0), (values["percent"], values["extra_mm"]))]
        pair("Rain in 24 hours", f"{mm[0]:.1f} mm", f"{mm[1]:.1f} mm", "Open-Meteo")
        df = flood.areas(city.id)
        before, after = (flood.with_rain(df["score"], x) for x in mm)
        row = flood.at(city.id, place.latitude, place.longitude) if place else None
        if row is not None:
            i = df.index[df["cell"] == row.cell][0]
            pair(f"Flood score at {place.name}, out of 100", str(before[i]), str(after[i]), "NEXORA flood map")
            out.v["why"] = [out.add("Why", w, "Map score", "Copernicus heights and OpenStreetMap") for w in flood.reasons(row)]
            out.v["score"], out.v["most"] = int(after[i]), int(row.score)
        elif place:
            out.limits.append(f"{place.name} is outside the mapped part of {city.name}.")
        pair("Areas scoring over 60", str(int((before > 60).sum())), str(int((after > 60).sum())), "NEXORA flood map")
        out.v["same"] = abs(mm[1] - mm[0]) < 0.05
        if out.v["same"] and values["percent"]:
            out.limits.append("No rain is forecast, so a percentage changes nothing. Add an amount in mm to see an effect.")
        full = flood.settings()["full_rain_mm"]
        if mm[1] > full:
            out.limits.append(f"Scores stop rising at {full:g} mm in a day. Real flooding would keep getting worse.")
        out.limits.append(flood.trust(city.id))
    elif kind == "heat":
        f = None
        if place:
            spot, _ = places.weather_at(place, city)
            f = spot[spot["data_type"] == "forecast"] if len(spot) else None
        if f is None or f.empty:
            f, _ = live.forecast(city)
        hourly = f.pivot_table(index="observed_at", columns="metric", values="value", aggfunc="last")
        days = int(values["days"])
        if not {"temperature", "humidity"} <= set(hourly):
            out.limits.append("There is no temperature and humidity forecast right now, so this can't be run.")
            return out
        before, after = (scenario.hotter(hourly[["temperature", "humidity"]].dropna(), now, d, days) for d in (0, values["degrees"]))
        if len(before) < 20 * days:
            out.limits.append(f"The forecast does not cover {days} full days, so this can't be run.")
            return out
        pair("Highest temperature", *(f"{d['temperature'].max():.0f} °C" for d in (before, after)), "Open-Meteo")
        pair("Feels like, at most", *(f"{d['feels'].max():.0f} °C" for d in (before, after)), "US National Weather Service heat index")
        out.v["levels"] = [scenario.heat_level(d["feels"].max()) for d in (before, after)]
        out.limits.append("The heat index is for shade and light wind. Direct sun can feel much hotter.")
        if after["temperature"].max() > scenario.HEAT_LIMIT:
            out.limits.append("This is hotter than the published heat index chart goes, so the feels-like value is a stretch.")
    elif kind == "pollution":
        rated = aqi.stations(_hours(city), now).dropna(subset=["aqi", "pm25_24h"])
        if rated.empty:
            out.limits.append(f"No station in {city.name} has enough hours of data for an AQI right now, so this can't be run." if city.id != "salem"
                              else "Salem has no air-quality station in OpenAQ, so this can't be run.")
            return out
        before, after = scenario.polluted(rated, 0), scenario.polluted(rated, values["percent"])
        name = f"AQI, average of {len(rated)} stations"
        if place:
            near = places.nearest(rated, place).iloc[0]
            before, after = (d[d["location_id"] == near["location_id"]] for d in (before, after))
            name = f"AQI at {near['location_name']}, {near['km']:.1f} km away"
        means = [round(d["aqi"].astype(float).mean()) for d in (before, after)]
        pair(name, *(f"{m}, {aqi.category(m)}" for m in means), "OpenAQ, with India's AQI rule", "Observed")
        out.limits.append("This AQI uses PM2.5, PM10 and NO2 only. The official one can be higher.")
    else:
        hours, meta = _hours(city), predict_air.info(city.id)
        table = predict_air.weather(city)[0] if meta and len(hours) else None
        if table is None:
            out.limits.append(f"{city.name} has no PM2.5 model, because it has no stations to learn from." if not meta else
                              "The station readings or the model's weather forecast are missing right now, so this can't be run.")
            return out
        new = scenario.changed_weather(table, now, values["wind_percent"], values["rain_mm"])
        before, after = (predict_air.forecast(hours, w, now, city.id) for w in (table, new))
        if before.empty:
            out.limits.append("No station has recent enough PM2.5 readings, so this can't be run.")
            return out
        name = f"middle of {before['station'].nunique()} stations"
        if place:
            station = places.nearest(before, place).iloc[0]
            before, after = (d[d["station"] == station["station"]] for d in (before, after))
            name = f"{station['name']}, {station['km']:.1f} km away"
        for h, ahead in predict_air.AHEAD.items():
            x, y = (d[d["horizon"] == h]["model"].median() for d in (before, after))
            if pd.notna(x):
                pair(f"PM2.5 in about {ahead} hours, {name}", f"{x:.0f} µg/m³", f"{y:.0f} µg/m³", "NEXORA PM2.5 model")
        out.limits += [f"Beyond what the model learned: this has {p}, so the result is a guess." for p in scenario.outside_learned(city.id, new, now)]
        miss = meta["test"]["27"]["model"]["mae"]
        out.limits.append(f"The 24-hour forecast missed by {miss:.0f} µg/m³ on average in testing. A smaller change than that means no clear difference.")
    return out


# Roads, coverage and accuracy -------------------------------------------------------------------------------------

def route(city: City, start: places.Place, end: places.Place) -> Found:
    out = Found()
    best, _ = roads.trip(city.id, None, (start.latitude, start.longitude), (end.latitude, end.longitude))
    if best is None:
        out.limits.append("I found no way between those two places on the road map.")
        return out
    source = "OpenStreetMap roads, with assumed speeds"
    out.v["time"] = out.add(f"{start.name} to {end.name}, time", f"{best.seconds / 60:.0f} minutes", "Model estimate", source)
    out.v["km"] = out.add(f"{start.name} to {end.name}, distance", f"{best.metres / 1000:.1f} km", "Model estimate", source)
    main = sorted((s for s in roads.steps(best) if s[0] != "Unnamed road"), key=lambda s: -s[1])[:3]
    out.v["via"] = [n for n, _ in roads.steps(best) if n in {m[0] for m in main}]
    out.v["via"] = list(dict.fromkeys(out.v["via"]))
    if out.v["via"]:
        out.add("Mostly on", ", ".join(out.v["via"]), "Model estimate", "OpenStreetMap")
    out.limits.append("The time is at normal speeds. It is not live traffic, so expect longer at busy hours.")
    return out


def coverage(city: City) -> Found:
    out = Found()
    everything, down = live.snapshot()
    df = everything[everything["city_id"] == city.id]
    n = ui.usable_stations(df, "pm25")["location_id"].nunique()
    out.v["stations"], out.v["down"] = n, down
    out.v["stations_text"] = out.add(f"PM2.5 stations reporting in 24 hours, {city.name}", str(n), "Observed", "OpenAQ")
    a = df[(df["source"] == "metar") & (df["metric"] == "temperature")]
    if len(a):
        out.v["airport_text"] = out.add("Newest airport report", age_text(a.iloc[-1]["observed_at"]), "Observed", city.airport_name)
    p = ui.usable_stations(df, "pm25")
    if len(p):
        out.v["air_text"] = out.add("Newest PM2.5 reading", age_text(p["observed_at"].max()), "Observed", "OpenAQ")
    out.v["flood"] = out.add("Flood map", "Checked" if flood.checked(city.id) else "Experimental", "Map score", "NEXORA flood map")
    return out


def accuracy(city: City) -> Found:
    out, meta = Found(), predict.info()
    m = meta["temperature"]["cities"][city.id]
    trained = f"{pd.Timestamp(meta['trained_at']).day} {pd.Timestamp(meta['trained_at']):%B %Y}"
    out.v["temp"] = out.add(f"Usual miss of the temperature model, {city.airport_name}", f"{m['model']['mae']:.1f} °C", "Model test",
                            f"NEXORA temperature model {meta['version']}", f"trained {trained}")
    out.v["raw"] = out.add("Usual miss of the plain forecast there", f"{m['raw']['mae']:.1f} °C", "Model test", "Open-Meteo")
    air = predict_air.info(city.id)
    if air:
        for h, ahead in predict_air.AHEAD.items():
            out.v[f"air{ahead}"] = out.add(f"Usual miss of the PM2.5 model, {ahead} hours ahead", f"{air['test'][str(h)][air['use'][str(h)]]['mae']:.0f} µg/m³",
                                           "Model test", f"NEXORA PM2.5 model {air['version']}", f"trained {pd.Timestamp(air['trained_at']).day} {pd.Timestamp(air['trained_at']):%B %Y}")
        out.limits.append("The PM2.5 model tends to be too low when the air is at its worst.")
    else:
        out.limits.append(f"{city.name} has no PM2.5 model, because it has no stations to learn from.")
    out.limits.append(f"Flood map: {flood.trust(city.id)}")
    return out


def compare(topic: str, ids: list[str]) -> Found:
    """One line per city, highest first."""
    out, everything = Found(v={"rows": []}), live.snapshot()[0]
    metric = {"air": "pm25", "humidity": "humidity", "wind": "wind_speed", "rain": "rain_reported"}.get(topic, "temperature")
    for city in map(city_of, ids):
        df = everything[everything["city_id"] == city.id]
        if metric == "pm25":
            rows = ui.usable_stations(df, metric)
            value = rows["value"].median() if len(rows) else None
            text, where = (f"{value:.0f} µg/m³" if len(rows) else "no stations"), f"middle of {len(rows)} stations"
            r = rows.sort_values("observed_at").iloc[(len(rows) - 1) // 2] if len(rows) else None
        else:
            rows = df[(df["source"] == "metar") & (df["metric"] == metric)]
            r = rows.iloc[-1] if len(rows) else None
            value = r["value"] if len(rows) else None
            text, where = (_text(metric, round(value), r["unit"]) if len(rows) else "no report"), city.airport_name
        name = f"{ui.METRIC[metric]}, {city.name}" + (f", {where}" if r is not None and metric == "pm25" else "")
        out.add(name, text, "Observed" if r is not None else "No data", "OpenAQ" if metric == "pm25" else city.airport_name, _age(r, city) if r is not None else "")
        out.v["rows"].append((city.name, value, text))
    out.v["rows"].sort(key=lambda x: (x[1] is None, -(x[1] or 0)))
    out.v["metric"] = ui.METRIC[metric]
    return out


