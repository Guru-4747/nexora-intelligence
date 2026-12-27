"""NEXORA INTELLIGENCE. Run with: streamlit run app.py"""
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from nexora import collector, store
from nexora.config import load_cities
from nexora.freshness import age_text, badge

st.set_page_config(page_title="NEXORA INTELLIGENCE", layout="wide")

LABEL = {"observed": "Observed", "model_estimate": "Model estimate"}
SOURCE = {"metar": "Airport METAR", "open_meteo": "Open-Meteo", "openaq": "OpenAQ"}
METRIC = {
    "temperature": "Temperature", "dew_point": "Dew point", "humidity": "Humidity",
    "wind_speed": "Wind speed", "pressure": "Pressure", "rain_reported": "Rain falling now",
    "precipitation_15min": "Rain, last 15 min", "precipitation_1h": "Rain, 1 hour",
    "pm25": "PM2.5", "pm10": "PM10", "no2": "NO2"}


def value_text(row) -> str:
    if row.metric == "rain_reported":
        return "Yes" if row.value else "No"
    return f"{row.value:g} {row.unit}"


st.title("NEXORA INTELLIGENCE")
cities = {c.name: c for c in load_cities()}
city = cities[st.sidebar.selectbox("City", list(cities))]
st.sidebar.caption(f"{city.latitude:.4f}, {city.longitude:.4f}  \nAirport: {city.airport}")

if st.sidebar.button("Fetch weather now"):
    with st.spinner("Fetching"):
        for name, r in collector.run(["metar", "open_meteo"]).items():
            if r["state"] == "failed":
                st.sidebar.error(f"{SOURCE[name]} failed. Showing the last saved values.")

st.header(city.name)
now_df = store.latest(store.load("current", 3))
now_df = now_df[now_df["city_id"] == city.id]

if now_df.empty:
    st.info("Nothing saved for this city yet. Press **Fetch weather now**, "
            "or run `python -m nexora.collector`.")
else:
    tz = ZoneInfo(city.timezone)
    st.dataframe(pd.DataFrame([{
        "Reading": METRIC[r.metric], "Value": value_text(r), "Type": LABEL[r.data_type],
        "Status": badge(r.source, r.observed_at), "Age": age_text(r.observed_at),
        "Reading time": r.observed_at.astimezone(tz).strftime("%d %b, %H:%M"),
        "Place": r.location_name, "Source": SOURCE[r.source],
        "Check": "Suspect" if r.quality_flag != "ok" else "",
    } for r in now_df.sort_values(["source", "location_name", "metric"]).itertuples()]),
        hide_index=True, width="stretch", height="content")

if now_df[now_df["source"] == "openaq"].empty:
    st.caption("Air quality: no station data saved for this city.")

st.divider()
st.caption(
    "Educational prototype. Values are not official warnings or emergency instructions. "
    "Sources: Aviation Weather Center (NOAA), Open-Meteo.com (CC BY 4.0), OpenAQ and its data providers.")
