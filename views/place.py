"""Find a place: conditions at one spot inside the city."""
import pandas as pd
import streamlit as st

from nexora import charts, live, places, ui
from nexora.freshness import age_text, badge

EXAMPLES = {"bengaluru": "Koramangala", "chennai": "T Nagar", "salem": "Fairlands",
            "mumbai": "Bandra", "delhi": "Connaught Place", "hyderabad": "Hitec City"}
FAR_KM = 5

city = ui.current_city()
st.title("Find a place")

with st.form("find", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    text = left.text_input(f"Area, landmark or coordinates in {city.name}", key=f"text-{city.id}",
                           placeholder=f"For example {EXAMPLES[city.id]}", max_chars=100)
    right.form_submit_button("Search", width="stretch", type="primary")
st.caption("Your search goes to OpenStreetMap's Nominatim or Komoot's Photon to find the place. "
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
    "Which one?", found, format_func=lambda p: p.detail, key=f"pick-{city.id}-{text}")

st.header(place.name)
st.caption(place.detail)


@st.fragment(run_every="60s")
def conditions() -> None:
    weather, down = places.weather_at(place, city)
    if down:
        ui.warn_if_down(["open_meteo"])
    st.subheader("Weather at this spot")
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
stations = places.nearest(ui.usable_stations(df, "pm25"), place)


def describe(r) -> str:
    return (f"<b>{r.location_name}</b><br>{ui.METRIC[r.metric]}: {ui.value_text(r.metric, r.value, r.unit)}"
            f"<br>{ui.clock(r.observed_at, city)} ({age_text(r.observed_at)})")


st.subheader("On the map")
st.plotly_chart(charts.station_map(df, stations.head(5), city, ui.is_dark(), describe, place=place),
                width="stretch", config={"scrollZoom": True}, key="place-map")
st.caption("Green: your place. " + ("Blue: the nearest PM2.5 stations." if len(stations) else
                                    f"No PM2.5 station in {city.name} reported in 24 hours."))

if len(stations):
    st.dataframe(pd.DataFrame([{
        "Station": r.location_name, "Distance (km)": round(r.km, 1), "PM2.5 (µg/m³)": round(r.value),
        "Status": badge("openaq", r.observed_at), "Age": age_text(r.observed_at)}
        for r in stations.head(5).itertuples()]), hide_index=True, width="stretch")
