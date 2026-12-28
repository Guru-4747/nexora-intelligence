"""Scenario Lab: change one thing and compare it with today's values."""
import pandas as pd
import streamlit as st

from nexora import aqi, charts, flood, live, places, scenario, ui
from nexora.ml import predict_air

EXAMPLES = {"bengaluru": "Bellandur", "chennai": "Velachery", "salem": "Fairlands",
            "mumbai": "Kurla", "delhi": "Connaught Place", "hyderabad": "Begumpet"}
SIMULATED, REAL = ":orange-badge[Simulated]", ":violet-badge[Today's forecast]"
city, now, config = ui.current_city(), pd.Timestamp.now("UTC"), scenario.settings()

st.title(f"{city.name} Scenario Lab")
st.write("Change one thing and see what it would do, next to today's values. "
         "**These are what-if calculations, not predictions or warnings.**")
kinds = list(config)
kind = st.radio("Scenario", kinds, horizontal=True, format_func=lambda k: config[k]["title"])
this, sliders = config[kind], config[kind]["sliders"]
st.caption(f"How it is worked out: {this['readiness'][0].lower() + this['readiness'][1:]}. Details are at the bottom.")


def slide(box, name: str, label: str, form: str):
    s = sliders[name]
    return box.slider(label, s["min"], s["max"], s["start"], s["step"], format=form, key=f"{kind}-{name}")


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
    text = st.text_input(f"See it for one place in {city.name} (optional)", max_chars=100,
                         placeholder=f"For example {EXAMPLES[city.id]}", key=f"lab-place-{city.id}")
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
    hours = c.selectbox("Over the next", sliders["hours"], index=2, format_func=lambda h: f"{h} hours", key="rain-hours")
    place = pick_place()
    forecast, _ = live.forecast(city)
    hourly = forecast[forecast["metric"] == "precipitation_1h"].set_index("observed_at")["value"]
    today, covered = flood.rain_ahead(forecast, now)
    if covered < 20:
        return unavailable("There is no complete rain forecast for the next 24 hours.")
    changed = scenario.rain_total(hourly, now, percent, extra, hours)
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
    st.subheader(f"{moved:,} of {len(df):,} areas change band")
    if not flood.checked(city.id):
        st.warning(f"**Experimental map.** {flood.trust(city.id)}")
    for column, name, score, badge in zip(st.columns(2), ("Today", "Your scenario"), (before, after), (REAL, SIMULATED)):
        with column:
            st.markdown(f"**{name}** {badge}")
            fig = charts.flood_map(df.assign(shown=score), flood.shapes(city.id), None, city, ui.is_dark(), flood,
                                   flood.info(city.id)["list"].get("by", ""),
                                   "Today, with the rain forecast" if name == "Today" else "Simulated")
            st.plotly_chart(fig.update_layout(height=430), width="stretch", config={"scrollZoom": True},
                            key=f"lab-{name}-{city.id}")
    count = pd.DataFrame({"Today": scenario.bands(before).value_counts(), "Your scenario": scenario.bands(after).value_counts()})
    st.dataframe(count.reindex(scenario.BANDS[::-1]).rename_axis("Score band").reset_index(), hide_index=True, width="stretch")
    st.caption("Number of areas in each band. The same rain is used for the whole city, so areas differ only because of "
               "the land. Scores rank areas. They are not the chance of a flood or a water depth.")


def heat() -> None:
    a, b = st.columns(2)
    degrees = slide(a, "degrees", "Hotter by", "%.1f °C")
    days = b.selectbox("For the next", sliders["days"], format_func=lambda d: f"{d} day{'s' if d > 1 else ''}", key="heat-days")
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
