"""Cities: all six side by side, on one map."""
import html

import pandas as pd
import streamlit as st

from nexora import aqi, charts, flood, health, live, look, maps, ui
from nexora.config import load_cities
from nexora.freshness import badge

now = pd.Timestamp.now("UTC")
st.title("All six cities")
everything, down = live.snapshot()
ui.warn_if_down(down)
saved, _ = live.history("current", 5)
collected, _ = health.history()
got = {r.city.id: r for r in health.coverage(collected, now).itertuples()} if len(collected) else {}

rows = []
for c in load_cities():
    d = everything[everything["city_id"] == c.id]
    m = d[d["source"] == "metar"].set_index("metric")
    pm = ui.usable_stations(d, "pm25")
    rated = aqi.stations(saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == c.id)], now).dropna(subset=["aqi"])
    f, _ = live.forecast(c)
    mm, covered = flood.rain_ahead(f, now)
    has, g = "temperature" in m.index, got.get(c.id)
    # Of the hours of data this city could have had in the last day: airport reports, and PM2.5 at a typical station.
    share = ((g.airport_hours + (0 if pd.isna(g.hours) else min(g.hours, 24))) / 48 * 100) if g else None
    rows.append({"city": c, "temp": m.at["temperature", "value"] if has else None, "seen": m.at["temperature", "observed_at"] if has else None,
                 "humidity": m.at["humidity", "value"] if "humidity" in m.index else None, "wind": m.at["wind_speed", "value"] if "wind_speed" in m.index else None,
                 "pm": pm["value"].median() if len(pm) else None, "stations": len(pm), "rain": mm if covered >= 20 else None,
                 "aqi": round(rated["aqi"].astype(float).mean()) if len(rated) else None, "share": share})

scores = health.scores()
good = int((scores["Better by"] > 0).sum())
a, b, c, d = st.columns(4)
look.tile(a, "Cities covered", str(len(rows)), "cyan", "location_city", "city", note="Each one gets live weather, a forecast, a flood map and routes")
look.tile(b, "PM2.5 stations reporting", str(sum(r["stations"] for r in rows)), "blue", "sensors", "net", note="In the last 24 hours. Salem has none")
shares = [r["share"] for r in rows if r["share"] is not None]
look.tile(c, "Data received, average", f"{sum(shares) / len(shares):.0f}%" if shares else "No data", "green", "cell_tower", "net",
          note="Of the hourly airport and PM2.5 readings possible in 24 hours")
look.tile(d, "Models that beat simple methods", f"{good} of {len(scores)}", "violet", "model_training", "net", note="On average, on months they never saw")


def state(r) -> tuple[str, str]:
    """Full: weather and air. Limited: weather only."""
    if badge("metar", r["seen"]) in ("Stale", "Unavailable"):
        return "Delayed", look.TONES["amber"]
    return ("Limited", look.TONES["amber"]) if not r["stations"] else ("Live", look.TONES["green"])


left, right = st.columns([1.15, 1])
with look.panel("The cities on the map", "public", "Temperature at each airport", where=left):
    maps.india([maps.point(r["city"].latitude, r["city"].longitude, r["city"].name, "City", [
        f"Temperature: {r['temp']:.0f} °C" if r["temp"] is not None else "No airport report", f"AQI, 24 hours: {r['aqi']}" if r["aqi"] else "No AQI",
        f"Rain, next 24 hours: {r['rain']:.1f} mm" if r["rain"] is not None else "No rain forecast"],
        {"text": f"{r['temp']:.0f}°" if r["temp"] is not None else "–", "color": state(r)[1], "ink": "#06112a"}, tag=r["city"].name, anchor={"bengaluru": "right", "chennai": "left", "salem": "top"}.get(r["city"].id, "center")) for r in rows], height=500)
    st.caption("Borders are left out on purpose. Click a city for its values.")
with look.panel("City by city", "domain", where=right):
    cards = []
    for r in rows:
        word, color = state(r)
        temp = f"{r['temp']:.0f} °C" if r["temp"] is not None else "No report"
        share = f"{r['share']:.0f}%" if r["share"] is not None else "No data"
        cards.append(f'<div class="nx-city"><h4>{html.escape(r["city"].name)}<span class="nx-tag" style="--c:{color}">{word}</span></h4>'
                     f'<p>{temp} &nbsp;|&nbsp; {"AQI " + str(r["aqi"]) if r["aqi"] else "No AQI"}</p><div class="nx-ends"><span>Data received</span><span>{share}</span></div>'
                     f'<span class="nx-bar" style="display:block"><i style="width:{r["share"] or 0:.0f}%"></i></span></div>')
    st.html(f'<div class="nx-cities">{"".join(cards)}</div>')
    st.caption("**Limited** means there is no air-quality station, so only weather is live. Salem's airport also reports for only part of the day.")

names = [r["city"].name for r in rows]
with look.panel("Side by side", "bar_chart"):
    for column, (title, key, unit, color) in zip(st.columns(3), (("AQI, last 24 hours", "aqi", "", [maps.AQI_COLORS[aqi.category(r["aqi"])] if r["aqi"] else "#142a55" for r in rows]),
                                                                ("Temperature now, °C", "temp", "°C", charts.DARK["forecast"]),
                                                                ("Rain in the next 24 hours, mm", "rain", "mm", charts.DARK["measured"]))):
        column.markdown(f"**{title}**")
        column.plotly_chart(charts.by_city(names, [r[key] for r in rows], unit, color, 1 if key == "rain" else 0), width="stretch", key=f"cities-{key}")
with st.expander("The same as a table"):
    st.dataframe(pd.DataFrame([{
        "City": r["city"].name, "Temperature (°C)": r["temp"], "Humidity (%)": r["humidity"], "Wind (km/h)": r["wind"], "Weather status": badge("metar", r["seen"]),
        "PM2.5 (µg/m³)": r["pm"], "PM2.5 stations": r["stations"], "AQI": r["aqi"], "Rain, next 24 h (mm)": r["rain"]} for r in rows]),
        hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="%.0f") for k in ("Temperature (°C)", "Humidity (%)", "Wind (km/h)", "PM2.5 (µg/m³)")}
        | {"Rain, next 24 h (mm)": st.column_config.NumberColumn(format="%.1f")})
    st.caption("Weather is measured at each airport. PM2.5 is the middle station value; cities with few stations are less certain.")
