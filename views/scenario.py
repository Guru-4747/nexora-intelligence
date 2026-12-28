"""Scenario Lab: change one thing and compare it with today's values."""
import re

import numpy as np
import pandas as pd
import streamlit as st

from nexora import aqi, charts, flood, live, maps, places, scenario, typed, ui
from nexora.config import load_cities
from nexora.ml import predict_air

EXAMPLES = {"bengaluru": "Bellandur", "chennai": "Velachery", "salem": "Fairlands",
            "mumbai": "Kurla", "delhi": "Connaught Place", "hyderabad": "Begumpet"}
SIMULATED, REAL = ":orange-badge[Simulated]", ":violet-badge[Today's forecast]"
city, now, config = ui.current_city(), pd.Timestamp.now("UTC"), scenario.settings()

kinds = list(config)


def set_from(text: str) -> None:
    """Reads a typed scenario and moves the city, sliders and place to match. Runs before the page redraws."""
    state, t = st.session_state, typed.read(text)
    if re.search(r"\bfrom\s+\D+?\s+to\s+\D", text, re.I) or re.search(r"\b(clos\w*|shut|block\w*|detour)\b", text, re.I) and re.search(r"\b(road|rd|highway|street|flyover|orr|marg|salai)\b", text, re.I):
        state["lab-said"] = (False, ["That sounds like a route or a road closure. Open **Routes and closures** in the sidebar and type it there."])
        return
    if t.kind is None:
        state["lab-said"] = (False, ["I couldn't find a scenario in that. Mention rain, heat, pollution or wind, "
                                     "for example \"100 mm rain in Bellandur for 6 hours\"."])
        return
    cities, where = {c.id: c for c in load_cities()}, t.city or ui.current_city().id
    place = t.place or typed.known_place(text, maps.names(where))
    if not t.city:
        others = [c for c in cities if c != where and typed.known_place(place or text, maps.names(c))]
        if len(others) == 1 and not typed.known_place(place or text, maps.names(where)):
            where = others[0]
            place = place or typed.known_place(text, maps.names(where))
            t.notes.append(f"That place is in {cities[where].name}, so the city was changed.")
    town = cities[where]
    state["city"], state["lab-kind"] = town.name, t.kind
    state[f"lab-place-{where}"] = place
    values = dict(t.values)
    if t.total_mm is not None:
        values |= {"percent": -100, "extra_mm": t.total_mm}
    if t.reach is not None:
        f, _ = live.forecast(town)
        f = f[(f["metric"] == "temperature")
              & (f["observed_at"] <= pd.Timestamp.now("UTC") + pd.Timedelta(days=values["days"]))]
        if f.empty:
            state["lab-said"] = (False, ["There is no temperature forecast right now, so I can't work out how much hotter that is."])
            return
        values["degrees"] = t.reach - f["value"].max()
        if values["degrees"] < 0:
            t.notes.append(f"The forecast already reaches {f['value'].max():.0f} °C, so nothing was added.")
    said = [f"{config[t.kind]['title']} in {f'{place}, ' if place else ''}{town.name}"]
    for name, value in values.items():
        s = config[t.kind]["sliders"][name]
        if isinstance(s, dict):
            new = typed.fit(value, s["min"], s["max"], s["step"])
            if not s["min"] <= value <= s["max"] and not (name == "degrees" and value < 0):
                t.notes.append(f"{value:g} is outside the slider, so this uses {new:g}.")
            value = new
        state[f"{t.kind}-{name}"] = value
    v = {k: state[f"{t.kind}-{k}"] for k in values}
    said.append({"rain": lambda: (f"{v['extra_mm']} mm in {v['hours']} hours, in place of the forecast" if t.total_mm is not None
                                  else f"forecast rain {v['percent']:+d}%, plus {v['extra_mm']} mm, over {v['hours']} hours"),
                 "heat": lambda: f"{v['degrees']:g} °C hotter for {v['days']} day{'s' if v['days'] > 1 else ''}",
                 "pollution": lambda: f"PM2.5 {v['percent']:+d}%",
                 "wind": lambda: f"wind {v['wind_percent']:+d}%, {v['rain_mm']} mm extra rain"}[t.kind]())
    state["lab-said"] = (True, [": ".join(said) + ".", *t.notes])


st.title(f"{city.name} Scenario Lab")
st.write("Type what you want to try, or use the sliders, and compare it with today. "
         "**These are what-if calculations, not predictions or warnings.**")
with st.form("lab-type", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    left.text_input("Type a scenario", key="lab-text", max_chars=200,
                    placeholder=f"For example: 100 mm rain in {EXAMPLES[city.id]} for 6 hours")
    right.form_submit_button("Run", type="primary", width="stretch",
                             on_click=lambda: st.session_state.get("lab-text", "").strip() and set_from(st.session_state["lab-text"]))
tries = [f"100 mm rain in {EXAMPLES[city.id]} for 6 hours", f"{city.name} reaches 42 degrees", f"Pollution up 50% in {city.name}",
         f"Wind drops by half in {city.name}"]
for column, text in zip(st.columns(len(tries)), tries):
    column.button(text, on_click=set_from, args=(text,), width="stretch", key=f"try-{text}")
if said := st.session_state.get("lab-said"):
    ok, lines = said
    (st.success if ok else st.warning)(("**Understood.** " if ok else "") + " ".join(lines))

st.session_state.setdefault("lab-kind", kinds[0])
kind = st.radio("Scenario", kinds, horizontal=True, format_func=lambda k: config[k]["title"], key="lab-kind")
this, sliders = config[kind], config[kind]["sliders"]
st.caption(f"How it is worked out: {this['readiness'][0].lower() + this['readiness'][1:]}. Details are at the bottom.")


def slide(box, name: str, label: str, form: str):
    s, key = sliders[name], f"{kind}-{name}"
    st.session_state.setdefault(key, s["start"])
    return box.slider(label, s["min"], s["max"], step=s["step"], format=form, key=key)


def choose(box, name: str, label: str, start, form):
    key = f"{kind}-{name}"
    st.session_state.setdefault(key, start)
    return box.selectbox(label, sliders[name], format_func=form, key=key)


def unavailable(missing: str) -> None:
    st.info(f"**Unavailable.** {missing}")


def pair(title: str, before: str, after: str, notes=("", ""), tag: str = REAL) -> None:
    for column, name, value, badge, note in zip(st.columns(2), ("Today", "Your scenario"), (before, after),
                                                (tag, SIMULATED), notes):
        with column.container(border=True, height="stretch"):
            st.metric(f"{title}: {name.lower()}", value)
            st.markdown(badge)
            if note:
                st.caption(note)


def pick_place():
    """An optional spot, so the result can be read for one neighbourhood."""
    text = ui.suggest(st, f"See it for one place in {city.name} (optional)", places.known(city.id), f"lab-place-{city.id}", EXAMPLES[city.id])
    if not text.strip():
        return None
    with st.spinner("Searching"):
        found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes." if failed else
                   f"Nothing called \"{text}\" was found near {city.name}.")
        return None
    st.caption(f"{found[0].detail}. The search goes to OpenStreetMap's Nominatim or Komoot's Photon.")
    return found[0]


def rain() -> None:
    a, b, c = st.columns(3)
    percent = slide(a, "percent", "Change the forecast rain by", "%d%%")
    extra = slide(b, "extra_mm", "Extra rain", "%d mm")
    hours = choose(c, "hours", "Over the next", 24, lambda h: f"{h} hours")
    place = pick_place()
    forecast, _ = live.forecast(city)
    hourly = forecast[forecast["metric"] == "precipitation_1h"].set_index("observed_at")["value"]
    today, covered = flood.rain_ahead(forecast, now)
    if covered < 20:
        return unavailable("There is no complete rain forecast for the next 24 hours.")
    by_hour = [scenario.rain_hours(hourly, now, *change, hours) for change in ((0, 0), (percent, extra))]
    today, changed = (float(h.sum()) for h in by_hour)
    if today < 0.1 and percent and not extra:
        st.info("No rain is forecast, so a percentage changes nothing. Add extra rain to see an effect.")
    df, full = flood.areas(city.id), flood.settings()["full_rain_mm"]
    before, after = flood.with_rain(df["score"], today), flood.with_rain(df["score"], changed)
    moved = int((scenario.bands(before) != scenario.bands(after)).sum())
    pair("Rain in 24 hours", f"{today:.1f} mm", f"{changed:.1f} mm")
    if changed > full:
        st.warning(f"Scores stop rising at {full:g} mm, so rain beyond that shows no further change here. "
                   "In reality flooding would keep getting worse.")
    if place:
        row = flood.at(city.id, place.latitude, place.longitude)
        if row is None:
            st.info(f"{place.name} is outside the mapped area.")
        else:
            i = df.index[df["cell"] == row.cell][0]
            pair(f"Score at {place.name}", str(before[i]), str(after[i]),
                 ("", "; ".join(flood.reasons(row)).capitalize()))
            around = maps.landmarks(city.id, row.cell)
            if around:
                st.markdown(f"**Around {place.name}** (about 0.7 km²)\n" + "\n".join(f"- {x}" for x in around))
    st.subheader(f"{moved:,} of {len(df):,} areas change band")
    if not flood.checked(city.id):
        st.warning(f"**Experimental map.** {flood.trust(city.id)}")

    def steps(h: pd.Series) -> list[dict]:
        out, total = [{"total": 0, "power": 0, "text": "Start: 0 mm"}], 0.0
        for n, (t, mm) in enumerate(h.items(), 1):
            total += mm
            out.append({"total": total, "power": min(mm / 15, 1) ** 0.5 if mm > 0.05 else 0,
                        "text": f"{ui.clock(t, city)}, hour {n} of {len(h)}: {total:.0f} mm so far"})
        return out

    top = maps.top_areas(city.id)
    maps.show(city, shown=df["score"], pins=top, place=place, height=680, legend=maps.SCORE_LEGEND, key="rain",
              play={"kind": "rain", "water": True, "full": full, "today": steps(by_hour[0]), "scenario": steps(by_hour[1])})
    st.caption(f"{SIMULATED} Rain falls hour by hour and areas darken as it adds up. Press Today to compare. The red numbers are the "
               "ten places that score highest here. " + maps.HELP)

    st.subheader("Places to watch" if flood.checked(city.id) else "Highest-ranked places (experimental)")
    by_cell = [pd.Series(x.to_numpy(), index=df["cell"]) for x in (before, after)]
    st.dataframe(ui.area_table(top, city, *by_cell), hide_index=True, width="stretch")
    high = df.loc[after > 60, "cell"]
    inside = [maps.places(city.id)["areas"][c] for c in high]
    for column, title, value in zip(st.columns(4), ("Areas scoring over 60", "Hospitals and clinics in them", "Stations in them",
                                                    "Underpasses in them"),
                                    (len(high), sum(len(p["hospitals"]) for p in inside), sum(len(p["stations"]) for p in inside),
                                     sum(p["underpasses"] for p in inside))):
        with column.container(border=True, height="stretch"):
            st.metric(title, f"{value:,}")
            st.markdown(SIMULATED)
    st.caption("Counted from OpenStreetMap, so some may be missing or out of date. Being in a high-scoring area does not mean a "
               "building will flood.")
    st.subheader("Areas by score")
    count = pd.DataFrame({"Today": scenario.bands(before).value_counts(), "Your scenario": scenario.bands(after).value_counts()})
    st.dataframe(count.reindex(scenario.BANDS[::-1]).rename_axis("Score band").reset_index(), hide_index=True, width="stretch")
    st.caption("Number of areas in each band. The same rain is used for the whole city, so areas differ only because of "
               "the land. Scores rank areas. They are not the chance of a flood or a water depth.")


def heat() -> None:
    a, b = st.columns(2)
    degrees = slide(a, "degrees", "Hotter by", "%.1f °C")
    days = choose(b, "days", "For the next", 1, lambda d: f"{d} day{'s' if d > 1 else ''}")
    place = pick_place()
    where, forecast = f"{city.name} centre", None
    if place:
        spot, _ = places.weather_at(place, city)
        spot = spot[(spot["data_type"] == "forecast") & (spot["observed_at"] > now)] if len(spot) else spot
        if len(spot):
            where, forecast = place.name, spot
        else:
            st.warning(f"Open-Meteo did not answer for {place.name}, so this is for {where}.")
    if forecast is None:
        forecast, _ = live.forecast(city)
    hourly = forecast.pivot_table(index="observed_at", columns="metric", values="value", aggfunc="last")
    if not {"temperature", "humidity"} <= set(hourly):
        return unavailable("There is no temperature and humidity forecast right now.")
    hourly = hourly[["temperature", "humidity"]].dropna()
    before, after = (scenario.hotter(hourly, now, d, days) for d in (0, degrees))
    if len(before) < 20 * days:
        return unavailable(f"The forecast does not cover {days} full day{'s' if days > 1 else ''}.")
    st.caption(f"For {where}")
    pair("Highest temperature", *(f"{d['temperature'].max():.0f} °C" for d in (before, after)))
    pair("Feels like, at most", *(f"{d['feels'].max():.0f} °C" for d in (before, after)),
         [f"Heat index level: {scenario.heat_level(d['feels'].max())}" for d in (before, after)])
    if after["temperature"].max() > scenario.HEAT_LIMIT:
        st.warning("This is hotter than the 43 °C the published heat index chart goes up to, so the feels-like value is a stretch.")
    def steps(d: pd.DataFrame) -> list[dict]:
        return [{"power": min(max((r.feels - 24) / 26, 0), 1), "text": f"{ui.clock(r.Index, city)}: feels like {r.feels:.0f} °C"}
                for r in d.itertuples()]

    maps.show(city, place=place, height=560, key="heat",
              play={"kind": "heat", "rgb": "235,95,20", "today": steps(before), "scenario": steps(after)})
    st.caption(f"{SIMULATED} The orange glow gets stronger as it feels hotter. It is one value for the whole map. " + maps.HELP)
    st.subheader("Feels-like temperature by the hour")
    st.plotly_chart(charts.before_after(before["feels"], after["feels"], city, ui.is_dark(), "°C"), width="stretch", key="lab-heat")
    hot = [int((d["feels"] >= (90 - 32) / 1.8).sum()) for d in (before, after)]
    st.write(f"Hours at **Extreme caution** or above (32 °C and up): **{hot[0]}** today, **{hot[1]}** in your scenario.")
    st.caption("The heat index is for shade and light wind. Direct sun can feel much hotter. "
               "These levels are from the US National Weather Service and are not IMD heatwave warnings.")


def pollution() -> None:
    percent = slide(st, "percent", "Change PM2.5 by", "%d%%")
    place = pick_place()
    saved, down = live.history("current", 5)
    if down:
        ui.warn_if_down(["history"])
    rated = aqi.stations(saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)], now)
    rated = rated.dropna(subset=["aqi", "pm25_24h"])
    if rated.empty:
        return unavailable("There is no air-quality station near Salem in OpenAQ." if city.id == "salem" else
                           f"No station here has the {aqi.MIN_HOURS} hours of data an AQI needs.")
    before, after = scenario.polluted(rated, 0), scenario.polluted(rated, percent)
    observed = ":blue-badge[Observed]"
    means = [round(d["aqi"].astype(float).mean()) for d in (before, after)]
    pair("City average AQI", *(f"{m} · {aqi.category(m)}" for m in means),
         (f"Last 24 hours, {len(rated)} stations", f"PM2.5 changed by {percent:+d}% at every station"), observed)
    if place:
        near = places.nearest(before, place).iloc[0]
        new = after[after["location_id"] == near["location_id"]].iloc[0]
        note = f"{near['location_name']}, {near['km']:.1f} km from {place.name}"
        pair("Nearest station AQI", f"{near['aqi']:.0f} · {near['category']}", f"{new['aqi']:.0f} · {new['category']}",
             (note, note), observed)
    old, new_ = before.set_index("location_id"), after.set_index("location_id")
    maps.show(city, place=place, height=600, legend=ui.AQI_LEGEND, key="pollution", reach=True, points=[
        maps.point(r.latitude, r.longitude, r.location_name, "Air-quality station",
                   [f"Today: AQI {old.at[i, 'aqi']:.0f}, {old.at[i, 'category']}", f"Your scenario: AQI {r.aqi:.0f}, {r.category}"],
                   maps.aqi_look(r.aqi), maps.aqi_look(old.at[i, "aqi"])) for i, r in zip(new_.index, new_.itertuples())],
        play={"kind": "haze", "rgb": "120,100,70", **{k: [{"power": min(m / 400, 1), "text": f"City average AQI {m}: {aqi.category(m)}"}]
                                                       for k, m in zip(("today", "scenario"), means)}})
    st.caption(f"{SIMULATED} The numbers are each station's AQI, and the haze thickens with the city average. Press Today to compare. " + maps.HELP)
    moved = int((before["category"] != after["category"]).sum())
    st.subheader(f"{moved} of {len(rated)} stations change category")
    st.dataframe(pd.DataFrame({
        "Station": before["location_name"], "AQI today": before["aqi"].astype(int), "Category today": before["category"],
        "Simulated AQI": after["aqi"].astype(int), "Simulated category": after["category"]})
        .sort_values("Simulated AQI", ascending=False), hide_index=True, width="stretch")
    st.caption("From PM2.5, PM10 and NO2 only, so the official AQI can be higher. An AQI stops at 500.")


def wind() -> None:
    a, b = st.columns(2)
    percent = slide(a, "wind_percent", "Change the wind by", "%d%%")
    mm = slide(b, "rain_mm", "Extra rain, spread over each 24 hours", "%d mm")
    meta = predict_air.info(city.id)
    if meta is None:
        return unavailable(f"{city.name} has no PM2.5 model, because it has no stations to learn from.")
    place = pick_place()
    saved, down = live.history("current", 5)
    if down:
        ui.warn_if_down(["history"])
    hours = saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)]
    table, _ = predict_air.weather(city)
    if table is None or hours.empty:
        return unavailable("The model's weather forecast or the station readings are missing right now.")
    new = scenario.changed_weather(table, now, percent, mm)
    before, after = (predict_air.forecast(hours, w, now, city.id) for w in (table, new))
    if before.empty:
        return unavailable("No station has recent enough PM2.5 readings.")
    if place:
        before = places.nearest(before, place)
        before = before[before["station"] == before["station"].iloc[0]]
        after = after[after["station"] == before["station"].iloc[0]]
        note = f"{before['name'].iloc[0]}, {before['km'].iloc[0]:.1f} km from {place.name}"
    else:
        note = f"Middle of {before['station'].nunique()} stations"
    for h, ahead in predict_air.AHEAD.items():
        x, y = (d[d["horizon"] == h]["model"].median() for d in (before, after))
        if pd.isna(x):
            continue
        change = f". {y - x:+.0f} µg/m³ compared with today's forecast"
        pair(f"PM2.5 in about {ahead} hours", f"{x:.0f} µg/m³", f"{y:.0f} µg/m³", (note, note + change))
    day = [w[(w["time"] > now) & (w["time"] <= now + pd.Timedelta(hours=24))] for w in (table, new)]
    speed, far = [float(d["wind_speed_10m"].mean()) for d in day], [d[d["horizon"] == 27].set_index("station") for d in (before, after)]
    angle = np.deg2rad(day[0]["wind_direction_10m"])
    east, south = float(-np.sin(angle).mean()), float(np.cos(angle).mean())
    size = max((east**2 + south**2) ** 0.5, 1e-6)
    maps.show(city, place=place, height=600, legend=ui.PM_LEGEND[:-1], key="wind", reach=True, points=[
        maps.point(r.latitude, r.longitude, r.name, "Air-quality station",
                   [f"PM2.5 in about 24 hours, today's forecast: {far[0].at[i, 'model']:.0f} µg/m³", f"Your scenario: {r.model:.0f} µg/m³"],
                   maps.pm_look(r.model), maps.pm_look(far[0].at[i, "model"])) for i, r in zip(far[1].index, far[1].itertuples(index=False))],
        play={"kind": "wind", "dx": east / size, "dy": south / size,
              **{k: [{"power": min(v / 40, 1), "text": f"Average wind {v:.0f} km/h"}] for k, v in zip(("today", "scenario"), speed)}})
    st.caption(f"{SIMULATED} The numbers are PM2.5 in about 24 hours at each station. The streaks show the wind's speed and usual "
               "direction. Press Today to compare. " + maps.HELP)
    for problem in scenario.outside_learned(city.id, new, now):
        st.warning(f"**Beyond what the model learned.** This scenario has {problem}, so the result is a guess.")
    miss = meta["test"]["27"]["model"]["mae"]
    st.caption(f"In testing, the 24-hour forecast missed by {miss:.0f} µg/m³ on average at one station. Treat a smaller "
               "change than that as no clear difference. The model learned what usually happened together with calm or wet "
               "weather. That does not prove how much the weather itself would change the air.")


{"rain": rain, "heat": heat, "pollution": pollution, "wind": wind}[kind]()

st.subheader("What people can do")
st.caption("From published official advice, in our own words. We don't claim how much any step lowers the risk.")
for column, (when, steps) in zip(st.columns(len(this["advice"])), this["advice"].items()):
    with column:
        st.markdown(f"**{when}**\n" + "\n".join(f"- {s}" for s in steps))
st.markdown("In an emergency in India, call **112**.")
with st.expander("Method, data and sources"):
    st.markdown("\n".join([f"- **Formula:** {this['formula']}", f"- **Needs:** {', '.join(this['needs'])}.",
                           *(f"- [{s['name']}]({s['url']})" for s in this["sources"])]))
