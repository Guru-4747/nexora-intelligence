"""Flood susceptibility: which parts of Bengaluru are more likely to collect water."""
import pandas as pd
import streamlit as st

from nexora import charts, flood, live, places, ui
from nexora.freshness import age_text

city = ui.current_city()
st.title("Flood susceptibility")
if city.id != flood.CITY:
    st.info(f"This map covers Bengaluru only for now. Pick Bengaluru in the sidebar to see it instead of {city.name}.")
    st.stop()
st.write("**Susceptibility estimate, not a flood forecast.** It ranks areas of about 0.7 km² against each other "
         "by how easily water could collect there.")

df, meta = flood.areas(), flood.info()
forecast, down = live.forecast(city)
mm, covered = flood.rain_ahead(forecast, pd.Timestamp.now("UTC"))
if down:
    ui.warn_if_down(["open_meteo"])

full = flood.settings()["full_rain_mm"]
a, b = st.columns(2)
with a.container(border=True, height="stretch"):
    st.metric("Rain forecast, next 24 hours", f"{mm:.1f} mm" if covered >= 20 else "No data")
    st.markdown(":violet-badge[Forecast]")
    st.caption(f"Open-Meteo, city centre, downloaded {age_text(forecast['retrieved_at'].max())}" if len(forecast)
               else "Open-Meteo has not answered")
with b.container(border=True, height="stretch"):
    top = meta["score"]["points_in_top_fifth"]
    st.metric("BBMP flood points in the highest fifth", f"{top:.0%}")
    st.caption(f"Chance alone would give 20%. Checked on {meta['points_inside']} points BBMP listed in 2020.")

options = ["Terrain only", "With the rain forecast"]
choice = st.segmented_control("Show", options, default=options[0]) or options[0]
show_points = st.toggle("Show the points BBMP listed", value=False)
if choice == options[1]:
    if covered < 20:
        st.warning("There is no complete rain forecast right now, so only the terrain is shown.")
        choice = options[0]
    else:
        df["shown"] = flood.with_rain(df["score"], mm)
        st.caption(f"Terrain score × rain ÷ {full:g} mm, at most the terrain score. The forecast is one value for the "
                   "whole city, so differences between areas come from the land, not the rain. Short, intense "
                   "showers can flood roads even when the daily total is small.")
        if mm < 1:
            st.info("Almost no rain is forecast, so every area scores close to 0.")
if choice == options[0]:
    df["shown"] = df["score"]

event = st.plotly_chart(charts.flood_map(df, flood.shapes(), flood.points() if show_points else None, city,
                                         ui.is_dark(), flood),
                        width="stretch", config={"scrollZoom": True}, key="flood-map",
                        on_select="rerun", selection_mode="points")
st.caption(("Lighter" if ui.is_dark() else "Darker") + " blue means a higher score. Point at an area for the reasons, or click it. "
           "0 to 100 is the area's rank in the city, so 90 means more susceptible than 90% of areas.")


def explain(row, title: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}: {row.score} out of 100** ({flood.band(row.score).lower()})")
        why = flood.reasons(row)
        st.write(("Main reasons: " + "; ".join(why) + ".") if why else "No factor here is well above the city's average.")
        if row.reported:
            st.write(f"BBMP listed {row.reported} flood point{'s' if row.reported > 1 else ''} here in 2020"
                     + (f", {row.severe} of them severe." if row.severe else "."))


picked = [p.get("location") for p in (event.selection.points if event else []) if p.get("location")]
if picked:
    explain(next(df[df["cell"] == picked[0]].itertuples()), "The area you clicked")

st.subheader("Check a place")
with st.form("flood-place", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    text = left.text_input("Area or landmark in Bengaluru", placeholder="For example Bellandur", max_chars=100)
    right.form_submit_button("Check", width="stretch", type="primary")
if text.strip():
    with st.spinner("Searching"):
        found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes." if failed else
                   f"Nothing called \"{text}\" was found near Bengaluru.")
    else:
        row = flood.at(found[0].latitude, found[0].longitude)
        if row is None:
            st.info(f"{found[0].name} is outside the mapped area.")
        else:
            st.caption(found[0].detail)
            explain(row, found[0].name)
st.caption("The search goes to OpenStreetMap's Nominatim or Komoot's Photon.")

st.subheader("How well does it match reality?")
st.write(f"BBMP listed {meta['points_listed']} flood-vulnerable points in 2020, and {meta['points_inside']} fall inside "
         "the map. A useful ranking should put most of them in the higher bands, and it does. But many are not in the "
         "highest band, so **a low score does not mean an area is safe**.")
st.dataframe(pd.DataFrame([{"Score": x["band"], "Areas": x["cells"], "Listed points": x["points"],
                            "Areas with a listed point": x["cells_with_points"]} for x in meta["bands"][::-1]]),
             hide_index=True, width="stretch",
             column_config={"Areas with a listed point": st.column_config.NumberColumn(format="percent")})
with st.expander("Method, test and limits"):
    s, w = meta["score"], meta["without_near_drain"]
    st.markdown(f"""
- **Four factors, equal weights:** lower than nearby land, little height above the nearest channel, close to a mapped
  drain, and a large area draining through it. Slope was tried and left out, because it did not separate flood points.
- **Test:** picking one area with a listed point and one without, the map ranks them the right way round
  {s['auc']:.0%} of the time (95% range {s['auc_95'][0]:.0%} to {s['auc_95'][1]:.0%}; guessing gives 50%).
- **A fair warning about that test:** the list came from BBMP's stormwater drain department, so it may favour places
  near drains. Without the drain factor the figure is {w['auc']:.0%}.
- **Fitting the weights to the list** gave {meta['fitted_on_other_areas']['auc']:.0%} on areas it had not seen, so the
  simple version was kept.
- **The four factors were picked after comparing several with the same list,** so these figures may be slightly flattering.
- **It does not know about** drain size, blockages, pumps, underpasses, building work or repairs since 2020.
- **Heights** are satellite surface heights at 30 m, which include some buildings and trees.
- **Sources:** Copernicus GLO-30 heights, © OpenStreetMap contributors, and BBMP's May 2020 list published by
  [Citizen Matters](https://citizenmatters.in/bengaluru-rain-flooding-stormwater-drains-vulnerable-areas-list/).
""")
st.caption("For warnings, follow KSNDMC, IMD and the city corporations. Do not use this map for safety decisions.")
