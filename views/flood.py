"""Flood susceptibility: which parts of the city are more likely to collect water."""
import pandas as pd
import streamlit as st

from nexora import flood, live, look, maps, places, ui
from nexora.freshness import age_text

EXAMPLES = {"bengaluru": "Bellandur", "chennai": "Velachery", "salem": "Fairlands",
            "mumbai": "Kurla", "delhi": "Minto Road", "hyderabad": "Begumpet"}
city = ui.current_city()
df, meta = flood.areas(city.id), flood.info(city.id)
area = "a 10 km circle around Salem's centre" if city.id == "salem" else city.name
st.title(f"{city.name} flood susceptibility")
st.write(f"**Susceptibility estimate, not a flood forecast.** It ranks {len(df):,} areas of about 0.7 km² in {area} "
         "against each other by how easily water could collect there.")
if flood.checked(city.id):
    st.success(f"**Checked.** {flood.trust(city.id)}")
else:
    st.warning(f"**Experimental.** {flood.trust(city.id)}")
for gap in flood.gaps(city.id):
    st.caption(gap)

forecast, down = live.forecast(city)
mm, covered = flood.rain_ahead(forecast, pd.Timestamp.now("UTC"))
if down:
    ui.warn_if_down(["open_meteo"])

full = flood.settings()["full_rain_mm"]
a, b, c, d = st.columns(4)
look.tile(a, "Rain forecast, next 24 hours", f"{mm:.1f} mm" if covered >= 20 else "No data", "blue", "rainy", "rain", ":violet-badge[Forecast]",
          f"Open-Meteo, city centre, downloaded {age_text(forecast['retrieved_at'].max())}" if len(forecast) else "Open-Meteo has not answered")
if "score" in meta:
    look.tile(b, "Listed flood points in the highest fifth", f"{meta['score']['points_in_top_fifth']:.0%}", "green" if flood.checked(city.id) else "amber", "fact_check", "city",
              note=f"Chance alone would give about 20%. From {meta['points_inside']} places {meta['list']['by']} listed in {meta['list']['year']}.")
else:
    look.tile(b, "Listed flood points to test against", "None found", "amber", "fact_check", "city",
              note="Bengaluru's map uses the same method and was tested. That does not prove it works here.")
look.tile(c, "Typical distance to a drain", f"{df['drain_m'].median():.0f} m", "cyan", "water", "water", note="The middle area's average distance to a drain, stream or river that OpenStreetMap shows")
look.tile(d, "Land heights", "Copernicus 30 m", "green", "satellite_alt", "land", note="Satellite surface heights, which include some buildings and trees")

wide, side = st.columns([3, 1.15])
controls = look.panel("Map layers", "layers", where=side)
options = ["Terrain only", "With the rain forecast"]
choice = controls.segmented_control("Show", options, default=options[0]) or options[0]
points = flood.points(city.id)
show_points = points is not None and controls.toggle(f"Show the places {meta['list']['by']} listed", value=False)
if choice == options[1]:
    if covered < 20:
        controls.warning("There is no complete rain forecast right now, so only the terrain is shown.")
        choice = options[0]
    else:
        df["shown"] = flood.with_rain(df["score"], mm)
        controls.caption(f"Terrain score × rain ÷ {full:g} mm, at most the terrain score. The forecast is one value for the "
                   "whole city, so differences between areas come from the land, not the rain. Short, intense "
                   "showers can flood roads even when the daily total is small.")
        if mm < 1:
            controls.info("Almost no rain is forecast, so every area scores close to 0.")
if choice == options[0]:
    df["shown"] = df["score"]

top = maps.top_areas(city.id)
with look.panel(f"{city.name}, flood susceptibility", "location_on", where=wide):
    maps.show(city, shown=df["shown"], pins=top, listed=points if show_points else None, key="flood", height=660,
              legend=[*maps.SCORE_LEGEND, *([("#f47230", "Listed flood point")] if show_points else [])])
with controls:
    look.scale(maps.RAMP, "0, lowest", "50", "100, highest")
with look.panel("Highest-ranked places", "warning", "Checked map" if flood.checked(city.id) else "Experimental map", where=side):
    look.rows([{"name": f"{i}. {r.name}", "value": r.score, "bar": r.score, "color": maps.RAMP[min(r.score // 17, 5)],
                "note": "; ".join(flood.reasons(r, 1)).capitalize()} for i, r in enumerate(top.head(5).itertuples(), 1)])
st.caption("Blue is a low score, then yellow, orange and red for the highest. The numbered pins mark the ten highest-ranked places. " + maps.HELP + " "
           "0 to 100 is the area's rank in the city, so 90 means it scores higher than 90% of areas. "
           "Scores can't be compared between cities.")

st.subheader("The ten highest-ranked places")
st.dataframe(ui.area_table(top, city), hide_index=True, width="stretch")
st.caption("Ranked by the land only. Hospitals, stations, schools and underpasses are the ones OpenStreetMap shows inside "
           "each area, so some may be missing or out of date.")

st.subheader("Check a place")
with st.form("flood-place", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    text = ui.suggest(left, f"Area or landmark in {city.name}", places.known(city.id), f"flood-text-{city.id}", EXAMPLES[city.id])
    right.form_submit_button("Check", width="stretch", type="primary")
if text.strip():
    with st.spinner("Searching"):
        found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes." if failed else
                   f"Nothing called \"{text}\" was found near {city.name}.")
    else:
        row = flood.at(city.id, found[0].latitude, found[0].longitude)
        if row is None:
            st.info(f"{found[0].name} is outside the mapped area.")
        else:
            st.caption(found[0].detail)
            ui.flood_card(row, found[0].name, city)
st.caption("The search goes to OpenStreetMap's Nominatim or Komoot's Photon. "
           "Find a place shows weather and air quality for the same spot.")

if "score" in meta:
    st.subheader("How well does it match reality?")
    s, w = meta["score"], meta["without_near_drain"]
    if flood.checked(city.id):
        st.write(f"{meta['list']['by']} listed {meta['points_listed']} flood-vulnerable points in {meta['list']['year']}, "
                 f"and {meta['points_inside']} fall inside the map. A useful ranking should put most of them in the "
                 "higher bands, and it does. But many are not in the highest band, so **a low score does not mean an "
                 "area is safe**.")
    else:
        st.write(f"Poorly, as far as we can tell. {meta['list']['by']}'s {meta['list']['year']} list has "
                 f"{meta['list']['listed']} spots, given as street names. We could place {meta['points_inside']} of them "
                 "on the map with confidence, too few for a firm answer. The scores of those places look no "
                 "different from the rest of the city.")
    st.dataframe(pd.DataFrame([{"Score": x["band"], "Areas": x["cells"], "Listed points": x["points"],
                                "Areas with a listed point": x["cells_with_points"]} for x in meta["bands"][::-1]]),
                 hide_index=True, width="stretch",
                 column_config={"Areas with a listed point": st.column_config.NumberColumn(format="percent")})

with st.expander("Method, test and limits"):
    lines = ["**Four factors, equal weights:** lower than nearby land, little height above the nearest channel, close to a "
             "mapped drain, and a large area draining through it."]
    if "score" in meta:
        lines += [f"**Test:** picking one area with a listed point and one without, the map ranks them the right way round "
                  f"{s['auc']:.0%} of the time (95% range {s['auc_95'][0]:.0%} to {s['auc_95'][1]:.0%}; guessing gives 50%). "
                  f"Without the drain factor it is {w['auc']:.0%}."]
    if city.id == "bengaluru":
        lines += ["**A fair warning about that test:** the list came from BBMP's stormwater drain department, so it may "
                  "favour places near drains.",
                  f"**Fitting the weights to the list** gave {meta['fitted_on_other_areas']['auc']:.0%} on areas it had not "
                  "seen, so the simple version was kept.",
                  "**The four factors were picked after comparing several with the same list,** so these figures may be "
                  "slightly flattering."]
    else:
        lines += ["**The factors and weights were chosen for Bengaluru** and used here unchanged."]
    lines += ["**It does not know about** drain size, blockages, pumps, underpasses, building work or repairs.",
              "**Heights** are satellite surface heights at 30 m, which include some buildings and trees.",
              "**Sources:** Copernicus GLO-30 heights, © OpenStreetMap contributors"
              + (f", and [{meta['list']['by']}'s {meta['list']['year']} list]({meta['list']['url']}), published by "
                 "Citizen Matters." if meta["list"] else ".")]
    st.markdown("\n".join(f"- {x}" for x in lines))
st.caption("For warnings, follow IMD, your state's disaster management authority and the city corporation. "
           "Do not use this map for safety decisions.")
