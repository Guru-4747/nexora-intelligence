"""Dashboard: what is happening now in one city, and how sure we can be."""
import pandas as pd
import streamlit as st

from nexora import aqi, flood, live, look, maps, ui
from nexora.freshness import age_text, badge

city = ui.current_city()
st.title(city.name)


@st.fragment(run_every="60s")
def now_cards() -> None:
    everything, down = live.snapshot()
    df = everything[everything["city_id"] == city.id]
    ui.warn_if_down(down)
    saved, _ = live.history("current", 2)
    past = saved[saved["city_id"] == city.id]

    row = st.columns(5)
    for column, (source, metric) in zip(row, [
            ("metar", "temperature"), ("metar", "humidity"), ("metar", "wind_speed"),
            ("metar", "rain_reported"), ("open_meteo", "precipitation_15min")]):
        ui.reading_card(column, df, source, metric, city, ui.trend(past, source, metric) if metric != "rain_reported" else None)

    for column, metric in zip(st.columns(3), ["pm25", "pm10", "no2"]):
        ui.station_card(column, df, metric, city, ui.trend(past, "openaq_hours", f"{metric}_1h"))
    st.caption(f"Page checked at {ui.clock(pd.Timestamp.now('UTC'), city)}. It checks again every minute. The small lines show the last 24 hours. "
               "Air quality is the middle of the city's stations, not an official AQI.")


now_cards()

everything, _ = live.snapshot()
df = everything[everything["city_id"] == city.id]
now = pd.Timestamp.now("UTC")
wide, side = st.columns([3, 1.15])
pm25 = ui.usable_stations(df, "pm25")
with look.panel("Where the readings come from", "location_on", where=wide):
    maps.show(city, points=[*ui.airport_point(df, city), *ui.pm_points(pm25, city)], legend=ui.PM_LEGEND, key="overview", height=560)
    st.caption(("The numbers are PM2.5 in µg/m³ and the airport's temperature. " if len(pm25) else
                f"No PM2.5 station within {city.search_radius_km:g} km reported in 24 hours. ") + maps.HELP)

with look.panel("Next 24 hours", "schedule", "Open-Meteo, city centre", where=side):
    fc, _ = live.forecast(city)
    ahead = fc[fc["observed_at"] <= now + pd.Timedelta(hours=24)]
    by = {m: ahead[ahead["metric"] == m].set_index("observed_at")["value"] for m in ("temperature", "precipitation_1h", "wind_speed")}
    if min(len(v) for v in by.values()) < 20:
        st.write("There is no complete forecast right now.")
    else:
        t, rain, wind = by["temperature"], by["precipitation_1h"], by["wind_speed"]
        look.rows([{"name": "Warmest", "value": f"{t.max():.0f} °C", "note": f"At {ui.clock(t.idxmax(), city)}"},
                   {"name": "Coolest", "value": f"{t.min():.0f} °C", "note": f"At {ui.clock(t.idxmin(), city)}"},
                   {"name": "Rain", "value": f"{rain.sum():.1f} mm", "note": f"Most in the hour to {ui.clock(rain.idxmax(), city)}" if rain.max() >= 0.1 else "No rain expected"},
                   {"name": "Strongest wind", "value": f"{wind.max():.0f} km/h", "note": f"At {ui.clock(wind.idxmax(), city)}"}])

with look.panel("AQI, last 24 hours", "masks", where=side):
    saved, _ = live.history("current", 5)
    rated = aqi.stations(saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)], now).dropna(subset=["aqi"])
    if rated.empty:
        st.write("No station near here is in OpenAQ." if city.id == "salem" else "No station has enough hours for an AQI right now.")
    else:
        mean = round(rated["aqi"].astype(float).mean())
        color = maps.AQI_COLORS[aqi.category(mean)]
        look.rows([{"name": aqi.category(mean), "value": mean, "bar": mean / 5, "color": color,
                    "note": f"Average of {len(rated)} stations, from PM2.5, PM10 and NO2. The official AQI can be higher."}])

with look.panel("Where water could collect", "flood", "Checked map" if flood.checked(city.id) else "Experimental map", where=side):
    look.rows([{"name": r.name, "value": r.score, "bar": r.score, "color": maps.RAMP[5]} for r in maps.top_areas(city.id, 4).itertuples()])
    st.caption("The highest-ranked areas by land alone. Not a flood forecast.")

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
