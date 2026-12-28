"""City report: a PDF of what the app knows right now."""
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from nexora import look, places, report, ui

EXAMPLES = {"bengaluru": "Bellandur", "chennai": "Velachery", "salem": "Fairlands", "mumbai": "Kurla", "delhi": "Hauz Khas", "hyderabad": "Begumpet"}
KEEP = 5
city, state = ui.current_city(), st.session_state
state.setdefault("reports", [])
st.title(f"{city.name} report")

left, middle, right = st.columns([1.05, 2.1, 1.05])
place, stop = None, False
with look.panel("Report builder", "edit_document", where=left):
    text = ui.suggest(st, f"One place in {city.name} (optional)", places.known(city.id), f"report-{city.id}", EXAMPLES[city.id])
    if text:
        with st.spinner("Searching"):
            found, failed = places.search(text, city)
        if found:
            place = found[0]
            st.caption(place.detail)
        else:
            stop = True
            st.warning("The place search did not answer. Try again in two minutes." if failed else f"Nothing called \"{text}\" was found near {city.name}.")
    st.markdown("**Sections to include**")
    chosen = tuple(k for k, name in report.SECTIONS.items() if st.checkbox(name, value=True, key=f"report-has-{k}"))
    st.caption("Sources and the disclaimer are always included.")
    if st.button("Make the report", type="primary", width="stretch", disabled=stop or not chosen, icon=":material/picture_as_pdf:"):
        with st.spinner("Collecting the latest values"):
            pdf, facts = report.make(city, place, chosen)
            made = datetime.now(timezone.utc)
            name = "-".join([city.name, *([place.name] if place else [])]).replace(" ", "-").replace("/", "-")
            state["reports"].insert(0, {"id": made.timestamp(), "city": city, "about": ", ".join([*([place.name] if place else []), city.name]), "made": made, "pdf": pdf,
                                        "facts": facts, "file": f"NEXORA-{name}-{made:%Y-%m-%d}", "sections": len(chosen)})
            del state["reports"][KEEP:]

latest = state["reports"][0] if state["reports"] else None
with look.panel("Preview", "visibility", latest["about"] if latest else "", where=middle):
    if not latest:
        st.write("Choose what to include and press **Make the report**. It shows here, and you can save it as a PDF to print or share.")
    else:
        st.success(f"Ready. It was made at {ui.clock(latest['made'], latest['city'])} and does not update, so make a new one for newer values.")
        a, b = st.columns(2)
        a.download_button("Download the PDF", latest["pdf"], f"{latest['file']}.pdf", "application/pdf", icon=":material/download:", type="primary", width="stretch")
        table = pd.DataFrame([{"What": f.name, "Value": f.value, "Type": f.kind, "Source": f.source, "Time": f.when} for f in latest["facts"]])
        b.download_button("Download the values (CSV)", table.to_csv(index=False).encode("utf-8-sig"), f"{latest['file']}.csv", "text/csv", icon=":material/table:", width="stretch")
        with st.container(height=640, border=False):
            for page in report.pictures(latest["pdf"]):
                st.image(page, width="stretch")

with look.panel("What goes in", "inventory_2", where=right):
    if latest:
        kinds = pd.Series([f.kind for f in latest["facts"]]).value_counts()
        look.rows([{"name": k, "value": int(n), "bar": n / len(latest["facts"]) * 100} for k, n in kinds.items()])
        st.caption(f"{len(latest['facts'])} values, each printed with its source and time.")
    else:
        look.rows([{"name": x.split(":")[0], "value": "", "note": x.split(": ", 1)[1].capitalize()} for x in report.SOURCES])
with look.panel("Recent reports", "history", "From this visit only", where=right):
    if not state["reports"]:
        st.write("None yet.")
    for r in state["reports"]:
        st.download_button(f"{r['about']}, {ui.clock(r['made'], r['city'])}", r["pdf"], f"{r['file']}.pdf", "application/pdf", icon=":material/download:", key=f"again-{r['id']}", width="stretch")
