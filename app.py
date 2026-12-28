"""NEXORA INTELLIGENCE. Run with: streamlit run app.py"""
import streamlit as st

from nexora import look
from nexora.config import ROOT

st.set_page_config(page_title="NEXORA INTELLIGENCE", page_icon=str(ROOT / "assets/icon.svg"), layout="wide")
look.apply()

page = st.navigation([
    st.Page("views/overview.py", title="Dashboard", icon=":material/dashboard:", default=True),
    st.Page("views/cities.py", title="Cities", icon=":material/location_city:"),
    st.Page("views/place.py", title="Find a place", icon=":material/location_searching:"),
    st.Page("views/weather.py", title="Weather", icon=":material/partly_cloudy_day:"),
    st.Page("views/flood.py", title="Flood map", icon=":material/flood:"),
    st.Page("views/roads.py", title="Routes and closures", icon=":material/directions_car:"),
    st.Page("views/air.py", title="Air quality", icon=":material/air:"),
    st.Page("views/scenario.py", title="Scenario Lab", icon=":material/deployed_code:"),
    st.Page("views/ask.py", title="Ask NEXORA", icon=":material/auto_awesome:"),
    st.Page("views/report.py", title="City report", icon=":material/summarize:"),
    st.Page("views/model.py", title="ML forecast", icon=":material/model_training:"),
    st.Page("views/health.py", title="Data health", icon=":material/monitor_heart:"),
], expanded=True)
look.sidebar()
look.topbar()
page.run()

st.caption(
    "NEXORA INTELLIGENCE is an educational prototype. Values are not official warnings or emergency "
    "instructions. Sources: Aviation Weather Center (NOAA), [Open-Meteo.com](https://open-meteo.com/) "
    "(CC BY 4.0), [OpenAQ](https://openaq.org/) and its data providers. Maps: [OpenFreeMap](https://openfreemap.org/) "
    "© OpenMapTiles, data from © OpenStreetMap contributors. Satellite: [Sentinel-2 cloudless](https://s2maps.eu) by EOX IT Services GmbH "
    "(contains modified Copernicus Sentinel data 2016 & 2017). Past airport reports: Iowa State University.")
