"""City Overview: what is happening now, and how sure we can be."""
import pandas as pd
import streamlit as st

from nexora import charts, live, ui
from nexora.config import load_cities
from nexora.freshness import age_text, badge

city = ui.current_city()
st.title(city.name)


@st.fragment(run_every="60s")
def now_cards() -> None:
    everything, down = live.snapshot()
    df = everything[everything["city_id"] == city.id]
    ui.warn_if_down(down)

    st.subheader("Weather")
    row = st.columns(5)
    for column, (source, metric) in zip(row, [
            ("metar", "temperature"), ("metar", "humidity"), ("metar", "wind_speed"),
            ("metar", "rain_reported"), ("open_meteo", "precipitation_15min")]):
        ui.reading_card(column, df, source, metric, city)

    st.subheader("Air quality")
    for column, metric in zip(st.columns(3), ["pm25", "pm10", "no2"]):
        ui.station_card(column, df, metric, city)
    st.caption("Single station readings, not an official AQI. India's AQI uses 24-hour averages; "
               "see the Air quality page.")

    checked = ui.clock(pd.Timestamp.now("UTC"), city)
    st.caption(f"Page checked at {checked}. It checks again every minute.")


now_cards()

everything, _ = live.snapshot()
df = everything[everything["city_id"] == city.id]

st.subheader("Where the readings come from")


def describe(r) -> str:
    return (f"<b>{r.location_name}</b><br>{ui.METRIC[r.metric]}: {ui.value_text(r.metric, r.value, r.unit)}"
            f"<br>{ui.clock(r.observed_at, city)} ({age_text(r.observed_at)})")


pm25 = ui.usable_stations(df, "pm25")
st.plotly_chart(charts.station_map(df, pm25, city, ui.is_dark(), describe),
                width="stretch", config={"scrollZoom": True}, key="map")
st.caption(("Blue: PM2.5 stations. " if len(pm25) else
            f"No PM2.5 station within {city.search_radius_km:g} km reported in 24 hours. ")
           + "Orange: the airport weather station.")

st.subheader("All cities")
rows = []
for c in load_cities():
    d = everything[everything["city_id"] == c.id]
    m = d[d["source"] == "metar"].set_index("metric")
    pm = ui.usable_stations(d, "pm25")
    has = "temperature" in m.index
    rows.append({
        "City": c.name,
        "Temperature (°C)": m.at["temperature", "value"] if has else None,
        "Humidity (%)": m.at["humidity", "value"] if "humidity" in m.index else None,
        "Wind (km/h)": m.at["wind_speed", "value"] if "wind_speed" in m.index else None,
        "Weather status": badge("metar", m.at["temperature", "observed_at"] if has else None),
        "PM2.5 (µg/m³)": pm["value"].median() if len(pm) else None,
        "PM2.5 stations": len(pm)})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
    "Temperature (°C)": st.column_config.NumberColumn(format="%.0f"),
    "Humidity (%)": st.column_config.NumberColumn(format="%.0f"),
    "Wind (km/h)": st.column_config.NumberColumn(format="%.0f"),
    "PM2.5 (µg/m³)": st.column_config.NumberColumn(format="%.0f")})
st.caption("Weather is measured at each airport. PM2.5 is the middle station value; "
           "cities with few stations are less certain.")

with st.expander(f"Every reading for {city.name}"):
    if df.empty:
        st.write("Nothing saved yet.")
    else:
        st.dataframe(pd.DataFrame([{
            "Reading": ui.METRIC[r.metric], "Value": ui.value_text(r.metric, r.value, r.unit),
            "Type": ui.TYPE[r.data_type], "Status": badge(r.source, r.observed_at),
            "Age": age_text(r.observed_at), "Reading time": ui.clock(r.observed_at, city),
            "Place": r.location_name, "Source": ui.SOURCE[r.source], "Note": r.coverage_note,
            "Check": "Suspect" if r.quality_flag != "ok" else "",
        } for r in df.sort_values(["source", "location_name", "metric"]).itertuples()]),
            hide_index=True, width="stretch")
