"""Find a place: everything the app knows about one spot inside the city."""
import pandas as pd
import streamlit as st

from nexora import aqi, flood, live, look, maps, places, ui
from nexora.freshness import age_text, badge
from nexora.ml import predict, predict_air
from nexora.sources.openaq import distance_km

EXAMPLES = {"bengaluru": "Koramangala", "chennai": "T Nagar", "salem": "Fairlands",
            "mumbai": "Bandra", "delhi": "Connaught Place", "hyderabad": "Hitec City"}
FAR_KM = 5

city = ui.current_city()
st.title("Find a place")

hero = st.container(border=True, key="hero-find")
with hero.form("find", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    text = ui.suggest(left, f"Area, landmark or coordinates in {city.name}", places.known(city.id), f"text-{city.id}", EXAMPLES[city.id])
    right.form_submit_button("Search", width="stretch", type="primary")
st.caption("Pick a suggestion, or type any address or landmark and press Enter. Anything not in the list goes to OpenStreetMap's Nominatim or Komoot's Photon to find the place. "
           "The place's position goes to Open-Meteo for its weather.")
if not text.strip():
    st.stop()

with st.spinner("Searching"):
    found, failed = places.search(text, city)
if not found:
    if failed:
        st.warning("The place search did not answer. Try again in two minutes, or enter coordinates.")
    else:
        st.info(f"Nothing called \"{text}\" was found within {places.MARGIN_KM} km of {city.name}. "
                "Check the spelling, or pick another city in the sidebar.")
    st.stop()
place = found[0] if len(found) == 1 else st.selectbox(
    "Which one?", found, format_func=lambda p: p.detail if p.detail.startswith(p.name) else f"{p.name}: {p.detail}", key=f"pick-{city.id}-{text}")

st.header(place.name)
st.caption(place.detail)


@st.fragment(run_every="60s")
def conditions() -> None:
    weather, down = places.weather_at(place, city)
    where = "this spot"
    if weather.empty:
        # Nothing for this point, so use the city centre's newest saved values, clearly labelled.
        everything, _ = live.snapshot()
        centre = everything[(everything["city_id"] == city.id) & (everything["data_type"] == "model_estimate")
                            & (everything["observed_at"] > pd.Timestamp.now("UTC") - pd.Timedelta(hours=6))]
        ahead, _ = live.forecast(city)
        parts = [d for d in (centre, ahead) if len(d)]
        if parts:
            weather, where = pd.concat(parts), f"{city.name} centre"
            st.warning(f"Open-Meteo did not answer for this spot. The weather below is for **{city.name} centre** instead.")
        else:
            st.warning("Open-Meteo did not answer, so there is no weather for this spot right now.")
    elif down:
        ui.warn_if_down(["open_meteo"])
    st.subheader(f"Weather at {where}")
    for column, metric in zip(st.columns(4), ["temperature", "humidity", "wind_speed", "precipitation_15min"]):
        rows = weather[(weather["metric"] == metric) & (weather["data_type"] == "model_estimate")]
        if rows.empty:
            ui.card(column, ui.METRIC[metric], "No data", "Unavailable", note="Open-Meteo has not answered")
            continue
        r = rows.iloc[-1]
        ui.card(column, ui.METRIC[metric], ui.value_text(metric, r["value"], r["unit"]),
                badge("open_meteo", r["observed_at"]), "model_estimate",
                f"Open-Meteo, {ui.clock(r['observed_at'], city)} ({age_text(r['observed_at'])})")
    st.caption("Calculated by a weather model with cells several kilometres wide, so nearby "
               "neighbourhoods can show the same value. There is no weather instrument at this spot.")

    st.subheader(f"Next 24 hours at {where}")
    now = pd.Timestamp.now("UTC")
    ahead = weather[(weather["data_type"] == "forecast") & (weather["observed_at"] <= now + pd.Timedelta(hours=24))]
    by = {m: ahead[ahead["metric"] == m].set_index("observed_at")["value"]
          for m in ("temperature", "precipitation_1h", "wind_speed")}
    if min(len(v) for v in by.values()) < 20:
        st.info("There is no complete forecast for this spot right now.")
    else:
        t, rain, wind = by["temperature"], by["precipitation_1h"], by["wind_speed"]
        wettest = f"Most in the hour to {ui.clock(rain.idxmax(), city)}" if rain.max() >= 0.1 else "No rain expected"
        for column, title, value, note in zip(
                st.columns(4), ("Warmest", "Coolest", "Total rain", "Strongest wind"),
                (f"{t.max():.0f} °C", f"{t.min():.0f} °C", f"{rain.sum():.1f} mm", f"{wind.max():.0f} km/h"),
                (f"At {ui.clock(t.idxmax(), city)}", f"At {ui.clock(t.idxmin(), city)}", wettest,
                 f"At {ui.clock(wind.idxmax(), city)}")):
            look.tile(column, title, value, *{"Warmest": ("amber", "thermostat", "city"), "Coolest": ("cyan", "ac_unit", "wind"), "Total rain": ("blue", "rainy", "rain"),
                                              "Strongest wind": ("blue", "air", "wind")}[title], ":violet-badge[Forecast]", f"Open-Meteo. {note}")

    everything, _ = live.snapshot()
    df = everything[everything["city_id"] == city.id]
    st.subheader("Air quality nearest to it")
    nearest = {m: places.nearest(ui.usable_stations(df, m), place) for m in ("pm25", "pm10", "no2")}
    for column, (metric, rows) in zip(st.columns(3), nearest.items()):
        if rows.empty:
            ui.card(column, ui.METRIC[metric], "No data", "Unavailable",
                    note=f"No station in {city.name} reported in 24 hours")
            continue
        r = rows.iloc[0]
        ui.card(column, ui.METRIC[metric], f"{r['value']:.0f} {r['unit']}", badge("openaq", r["observed_at"]),
                "observed", f"**{r['km']:.1f} km away** at {r['location_name']}  \nOpenAQ, "
                            f"{ui.clock(r['observed_at'], city)} ({age_text(r['observed_at'])})")
    known = [rows["km"].iloc[0] for rows in nearest.values() if len(rows)]
    if known and max(known) > FAR_KM:
        st.warning(f"At least one of these stations is more than {FAR_KM} km away. "
                   "Air at your place may be quite different.")
    elif known:
        st.caption("Measured at the station, not at your place. A busy road or fire nearby can change it a lot.")


conditions()

everything, _ = live.snapshot()
df = everything[everything["city_id"] == city.id]
saved, history_down = live.history("current", 5)
if history_down:
    ui.warn_if_down(["history"])
hours = saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)]


def far(km: float) -> str:
    return f"**{km:.1f} km away**" + (", so your place may be quite different" if km > FAR_KM else "")


st.subheader("AQI and PM2.5 forecast nearest to it")
left, right = st.columns(2)
with left.container(border=True, height="stretch", key="tile-amber-haze--aqi"):
    rated = aqi.stations(hours, pd.Timestamp.now("UTC")).dropna(subset=["aqi"])
    if rated.empty:
        st.metric("AQI, last 24 hours", "No data")
        st.caption(f"There is no air-quality station near {city.name} in OpenAQ." if city.id == "salem" else
                   f"No station in {city.name} has the {aqi.MIN_HOURS} hours of data that India's AQI needs.")
    else:
        r = places.nearest(rated, place).iloc[0]
        st.metric("AQI, last 24 hours", f"{int(r['aqi'])} · {r['category']}")
        st.markdown(":blue-badge[Observed]")
        st.caption(f"{r['location_name']}, {far(r['km'])}. 24 hours to {ui.clock(r['until'], city)}, "
                   "from PM2.5, PM10 and NO2 only.")
with right.container(border=True, height="stretch", key="tile-violet-haze--pm25-forecast"):
    meta = predict_air.info(city.id)
    fc = pd.DataFrame()
    if meta and len(hours):
        fc, air_down = predict_air.outlook(city, hours)
    if fc.empty:
        st.metric("PM2.5 in about 24 hours", "No data")
        st.caption(f"There is no PM2.5 forecast for {city.name}, because it has too little station data to learn from."
                   if not meta else "There are not enough recent station readings to make a forecast right now.")
    else:
        near = places.nearest(fc, place)
        near = near[near["station"] == near["station"].iloc[0]].set_index("horizon")
        r = near.iloc[0]
        last = near.index.max()
        st.metric(f"PM2.5 in about {predict_air.AHEAD[last]} hours", f"{near.at[last, 'best']:.0f} µg/m³")
        st.markdown(":violet-badge[Forecast]")
        soon = f"About {near.at[9, 'best']:.0f} in 6 hours. " if 9 in near.index and last != 9 else ""
        st.caption(f"{soon}Newest reading {r['v0']:.0f} at {ui.clock(r['t0'], city)}. {r['name']}, {far(r['km'])}. "
                   f"In testing it missed by {meta['test'][str(last)][meta['use'][str(last)]]['mae']:.0f} on average.")

st.subheader("ML temperature forecast at the airport")
with st.spinner("Running the model"):
    result, model_down = predict.outlook(city)
if result is None or result.ahead.empty:
    st.info("The model needs recent airport reports and forecasts, so there is no prediction right now.")
else:
    ahead = result.ahead
    for column, title, value, when in zip(
            st.columns(3), ("Warmest", "Coolest", "Highest hourly chance of rain"),
            (f"{ahead['best'].max():.0f} °C", f"{ahead['best'].min():.0f} °C", f"{ahead['rain_p'].max():.0%}"),
            (ahead["best"].idxmax(), ahead["best"].idxmin(), ahead["rain_p"].idxmax())):
        look.tile(column, f"{title} at the airport", value, *{"W": ("amber", "thermostat", "city"), "C": ("cyan", "ac_unit", "wind"), "H": ("blue", "rainy", "rain")}[title[0]],
                  ":violet-badge[Forecast]", f"At {ui.clock(when, city)}")
    airport = df[df["source"] == "metar"]
    gap = (f"It is {distance_km(place.latitude, place.longitude, airport['latitude'].iloc[-1], airport['longitude'].iloc[-1]):.0f}"
           " km from your place. " if len(airport) else "")
    st.caption(f"For {city.airport_name}, next 24 hours. {gap}The model only learned from airport readings, "
               "so it is not a forecast for your street.")

st.subheader("Flood susceptibility")
area = flood.at(city.id, place.latitude, place.longitude)
if area is None:
    st.info(f"{place.name} is outside the mapped part of {city.name}.")
else:
    ui.flood_card(area, "This area", city)
    st.caption(f"{flood.trust(city.id)} It ranks land in {city.name} by how easily water could collect. "
               "It is not a flood forecast, and a low score does not mean safe.")
    for text_ in flood.gaps(city.id):
        st.caption(text_)

stations = places.nearest(ui.usable_stations(df, "pm25"), place)


st.subheader("On the map")
if area is not None:
    around = maps.landmarks(city.id, area.cell)
    st.markdown(f"**{maps.area_name(city.id, area.cell)}**, the area around it (about 0.7 km²)"
                + ("".join(f"\n- {x}" for x in around) if around else ". OpenStreetMap lists no hospital, station or school in it."))
maps.show(city, points=[*ui.airport_point(df, city), *ui.pm_points(stations.head(5), city)], place=place,
          shown=flood.areas(city.id)["score"], legend=[("#22d3ee", "Your place"), *ui.PM_LEGEND],
          key="place", height=640)
st.caption(("The numbers are PM2.5 at the nearest stations. " if len(stations) else
            f"No PM2.5 station in {city.name} reported in 24 hours. ") + "The shading is the flood score, from blue for low to red for high. " + maps.HELP)

if len(stations):
    st.dataframe(pd.DataFrame([{
        "Station": r.location_name, "Distance (km)": round(r.km, 1), "PM2.5 (µg/m³)": round(r.value),
        "Status": badge("openaq", r.observed_at), "Age": age_text(r.observed_at)}
        for r in stations.head(5).itertuples()]), hide_index=True, width="stretch")
