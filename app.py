"""NEXORA INTELLIGENCE. Run with: streamlit run app.py"""
import streamlit as st

from nexora.config import load_cities

st.set_page_config(page_title="NEXORA INTELLIGENCE", layout="wide")

page = st.navigation([
    st.Page("views/overview.py", title="City Overview", icon=":material/location_city:", default=True),
    st.Page("views/ask.py", title="Ask NEXORA", icon=":material/forum:"),
    st.Page("views/place.py", title="Find a place", icon=":material/location_searching:"),
    st.Page("views/air.py", title="Air quality", icon=":material/air:"),
    st.Page("views/weather.py", title="Weather", icon=":material/partly_cloudy_day:"),
    st.Page("views/flood.py", title="Flood map", icon=":material/water_drop:"),
    st.Page("views/scenario.py", title="Scenario Lab", icon=":material/tune:"),
    st.Page("views/roads.py", title="Routes and closures", icon=":material/alt_route:"),
    st.Page("views/model.py", title="ML forecast", icon=":material/model_training:"),
    st.Page("views/health.py", title="Data health", icon=":material/monitor_heart:"),
    st.Page("views/report.py", title="City report", icon=":material/description:"),
])
st.sidebar.selectbox("City", [c.name for c in load_cities()], key="city")
st.sidebar.caption(
    "**Observed**: measured by an instrument  \n"
    "**Model estimate**: a weather model's value for now  \n"
    "**Forecast**: a model's value for later  \n"
    "**Simulated**: a what-if you chose, not a prediction")
st.sidebar.caption(
    "**Live, Delayed, Stale**: how old the reading is, compared with how often its source reports")

st.markdown("**NEXORA INTELLIGENCE**")
page.run()

st.divider()
st.caption(
    "NEXORA INTELLIGENCE is an educational prototype. Values are not official warnings or emergency "
    "instructions. Sources: Aviation Weather Center (NOAA), [Open-Meteo.com](https://open-meteo.com/) "
    "(CC BY 4.0), [OpenAQ](https://openaq.org/) and its data providers. Maps: [OpenFreeMap](https://openfreemap.org/) "
    "© OpenMapTiles, data from © OpenStreetMap contributors. Past airport reports: Iowa State University.")
