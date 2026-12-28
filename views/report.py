"""City report: a PDF of what the app knows right now."""
from datetime import datetime, timezone

import streamlit as st

from nexora import places, report, ui

EXAMPLES = {"bengaluru": "Bellandur", "chennai": "Velachery", "salem": "Fairlands", "mumbai": "Kurla", "delhi": "Hauz Khas", "hyderabad": "Begumpet"}
city, state = ui.current_city(), st.session_state
st.title(f"{city.name} report")
st.write("A PDF to save, print or share: conditions now, the next 24 hours, flood-prone areas with a map, official advice, helplines, "
         "model test results and every source.")
text = ui.suggest(st, f"Make it for one place in {city.name} (optional)", places.known(city.id), f"report-{city.id}", EXAMPLES[city.id])
place = None
if text:
    with st.spinner("Searching"):
        found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes." if failed else f"Nothing called \"{text}\" was found near {city.name}.")
        st.stop()
    place = found[0]
    st.caption(place.detail)
about = (city.id, place)
if st.button("Make the report", type="primary"):
    with st.spinner("Collecting the latest values"):
        state["report"] = (about, datetime.now(timezone.utc), report.build(city, place))
if state.get("report") and state["report"][0] == about:
    _, made, data = state["report"]
    name = "-".join([city.name, *([place.name] if place else [])]).replace(" ", "-").replace("/", "-")
    st.success(f"Ready. It was made at {ui.clock(made, city)} and does not update, so make a new one for newer values.")
    st.download_button("Download the PDF", data, f"NEXORA-{name}-{made:%Y-%m-%d}.pdf", "application/pdf", icon=":material/download:")
