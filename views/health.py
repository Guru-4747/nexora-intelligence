"""Data Health: is the data arriving, what is missing, and how good are the models."""
import pandas as pd
import streamlit as st

from nexora import charts, flood, health, live, look, ui
from nexora.config import load_cities
from nexora.freshness import age_text

city, now = ui.current_city(), pd.Timestamp.now("UTC")
st.title("Data health")
st.write("A collector on GitHub saves every source once an hour. This page reads what it saved, so you can see what arrived and what didn't.")
status, no_status = health.status()
df, no_history = health.history()
if no_status or no_history:
    st.warning("GitHub did not answer just now, so this page may be incomplete.")

if status:
    newest = max(pd.Timestamp(s["last_run"]) for s in status.values())
    late = now - newest > pd.Timedelta(hours=2)
    fine = all(s["state"] == "ok" for s in status.values())
    (st.success if fine and not late else st.warning)(f"{'**The collector is late.** ' if late else ''}Last run {age_text(newest)}, at {ui.clock(newest, city)}. "
                                         + ("Every source answered." if fine else "Not every source answered."))
    st.subheader("The last run")
    for column, (name, s) in zip(st.columns(len(status)), status.items()):
        ok, good = s["state"] == "ok", s.get("last_success")
        look.tile(column, health.SOURCES.get(name, name), {"ok": "Working", "failed": "Failed", "skipped": "Skipped"}.get(s["state"], s["state"]),
                  "green" if ok else "red" if s["state"] == "failed" else "amber", {"metar": "flight", "open_meteo": "cloud"}.get(name, "sensors"), "net",
                  f":{'green' if ok else 'red' if s['state'] == 'failed' else 'gray'}-badge[{'Answered' if ok else 'No answer'}]",
                  s["detail"] if ok else f"Last worked {age_text(pd.Timestamp(good)) if good else 'never'}. {s['detail'][:140]}")

with look.panel("How the data flows", "account_tree"):
    st.html('<div class="nx-flow">'
            '<div style="--c:#3b8bff"><b>Sources</b>Airport reports, Open-Meteo, OpenAQ. OpenStreetMap and Copernicus heights for the maps</div>'
            '<div style="--c:#22d3ee"><b>Checks</b>Every value needs a unit, a place, a time and a sensible size. Odd ones are marked suspect</div>'
            '<div style="--c:#22d3ee"><b>History</b>GitHub saves every source once an hour, one file a day</div>'
            '<div style="--c:#ffb020"><b>Models and rules</b>Temperature, rain and PM2.5 models, India\'s AQI rule, the flood ranking</div>'
            '<div style="--c:#34d399"><b>What you see</b>Pages, Ask NEXORA and the PDF report, all from the same values</div></div>')

if len(df):
    st.subheader("The last 48 hours")
    grid = health.hours(df, now)
    n = health.counts(grid)
    with look.panel("Hours saved by each source", "grid_on", "Green: saved. Orange with a cross: nothing saved. Dark: not collecting yet"):
        st.plotly_chart(charts.saved_hours(grid, health.SOURCES, city, ui.is_dark()), width="stretch", key="health-hours")
    for r in n.itertuples():
        missed = "" if not r.missed else " Missed: " + ", ".join(ui.clock(t + pd.Timedelta(minutes=17), city) for t in r.missed[:6]) + (" and more" if len(r.missed) > 6 else "") + "."
        st.markdown(f"- **{health.SOURCES[r.source]}:** saved in {r.saved} of {r.expected} hours.{missed}" if r.expected else f"- **{health.SOURCES[r.source]}:** nothing saved in this time.")
    st.caption("A missed hour means nothing new was saved from that source, because it was down, slow or had nothing new. Airport reports and hourly averages "
               "are fetched again for past hours, so later runs usually fill those gaps. Open-Meteo and OpenAQ's latest readings can't be filled in later.")

    st.subheader("What each city gets")
    st.dataframe(pd.DataFrame([{
        "City": r.city.name, "Airport hours, of 24": r.airport_hours, "PM2.5 stations": r.pm25, "PM10 stations": r.pm10, "NO2 stations": r.no2,
        "PM2.5 hours at a typical station, of 24": r.hours, "Readings marked suspect": r.suspect,
        "Newest reading": age_text(r.newest) if pd.notna(r.newest) else "None", "Flood map": "Checked" if flood.checked(r.city.id) else "Experimental"}
        for r in health.coverage(df, now).itertuples()]), hide_index=True, width="stretch",
        column_config={"PM2.5 hours at a typical station, of 24": st.column_config.NumberColumn(format="%.0f")})
    st.caption("Last 24 hours. Salem has no air-quality station in OpenAQ, so its air pages stay empty instead of showing a guess. "
               "Suspect readings are kept but never used in averages.")

st.subheader("What the app itself can reach")
_, down = live.snapshot()
for name, label in (("metar", "Airport reports"), ("open_meteo", "Open-Meteo"), ("history", "Saved history on GitHub")):
    st.markdown(f"- **{label}:** " + ("not answering, so the app shows saved values with their real age" if name in down else "answering"))

st.subheader("How good the models are")
table = health.scores()
st.dataframe(table[["Model", "City", "Average miss", "Best simple method", "Unit", "Better by"]], hide_index=True, width="stretch", height=38 * (len(table) + 1),
             column_config={**{k: st.column_config.NumberColumn(format="%.2f") for k in ("Average miss", "Best simple method")},
                            "Better by": st.column_config.NumberColumn(format="%.0f%%")})
st.caption("Tested on months the models never saw. Smaller misses are better. All the PM2.5 models are too low in the worst hours. "
           "Salem has no PM2.5 model. The flood maps are rankings, not models: "
           + "; ".join(f"{c.name} {'checked' if flood.checked(c.id) else 'experimental'}" for c in load_cities()) + ".")
