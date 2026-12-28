"""Weather: the last seven days measured, up to three days forecast."""
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from nexora import charts, live, look, maps, ui
from nexora.freshness import age_text
from nexora.ml import predict

city, now = ui.current_city(), pd.Timestamp.now("UTC")
st.title(f"{city.name} weather")

week, week_down = live.measured_week(city)
fc, fc_down = live.forecast(city)
ui.warn_if_down([n for n, bad in (("metar", week_down), ("open_meteo", fc_down)) if bad])
everything, _ = live.snapshot()
df = everything[everything["city_id"] == city.id]
ahead = fc[fc["observed_at"] <= now + pd.Timedelta(hours=24)]
by = {m: ahead[ahead["metric"] == m].set_index("observed_at")["value"] for m in ("temperature", "precipitation_1h", "wind_speed")}
full = min(len(v) for v in by.values()) >= 20

a, b, c, d = st.columns(4)
ui.reading_card(a, df, "metar", "temperature", city, ui.trend(week, "metar", "temperature"))
rain = by["precipitation_1h"]
look.tile(b, "Rain, next 24 hours", f"{rain.sum():.1f} mm" if full else "No data", "blue", "rainy", "rain", ui.tags(data_type="forecast") if full else "",
          ("No rain expected" if rain.max() < 0.1 else f"Most in the hour to {ui.clock(rain.idxmax(), city)}") + ". Open-Meteo, city centre" if full else "Open-Meteo has not answered", rain.tolist())
ui.reading_card(c, df, "metar", "humidity", city, ui.trend(week, "metar", "humidity"))
ui.reading_card(d, df, "metar", "wind_speed", city, ui.trend(week, "metar", "wind_speed"))

wide, side = st.columns([3, 1.15])
if full:
    t, wind = by["temperature"], by["wind_speed"]
    wet = rain.sum() >= 1
    steps = [{"total": 0, "power": min(rain.get(h, 0) / 15, 1) ** 0.5 if wet else min(wind.get(h, 0) / 40, 1),
              "text": f"{ui.clock(h, city)}: {t[h]:.0f} °C, wind {wind.get(h, 0):.0f} km/h, rain {rain.get(h, 0):.1f} mm"} for h in t.index]
    with look.panel(f"{city.name}, hour by hour", "map", "Forecast, one value for the whole city", where=wide):
        maps.show(city, points=ui.airport_point(df, city), height=520, key="weather", whole=True, legend=[("#f47230", "Airport weather")],
                  play={"kind": "rain" if wet else "wind", "single": True, "dx": 0.9, "dy": 0.3, "full": 1, "today": steps, "scenario": steps})
        st.caption(("The rain gets heavier with the forecast. " if wet else "The streaks get faster with the forecast wind. They don't show its direction. ")
                   + "This is a forecast, not radar: no free live rain radar covers these cities. " + maps.HELP)

result, _ = predict.outlook(city)
if result is not None and len(result.ahead):
    with look.panel("Highest hourly chance of rain", "umbrella", "Our model, at the airport, next 24 hours", where=side):
        st.plotly_chart(charts.gauge(result.ahead["rain_p"].max()), width="stretch", key="rain-gauge", config={"displayModeBar": False})
        st.caption(f"At {ui.clock(result.ahead['rain_p'].idxmax(), city)}. The ML forecast page shows how good this model is.")
if len(fc):
    with look.panel("Day by day", "calendar_month", "Lowest to highest, and rain", where=side):
        local = fc.assign(day=fc["observed_at"].dt.tz_convert(ZoneInfo(city.timezone)).dt.strftime("%a %d %b"))
        table = local.pivot_table(index="day", columns="metric", values="value", sort=False, aggfunc=["min", "max", "sum", "size"])
        look.rows([{"name": day, "value": f"{r[('min', 'temperature')]:.0f} to {r[('max', 'temperature')]:.0f} °C",
                    "note": f"{r[('sum', 'precipitation_1h')]:.1f} mm of rain, wind up to {r[('max', 'wind_speed')]:.0f} km/h, {r[('size', 'temperature')]:.0f} hours covered"}
                   for day, r in table.iterrows()])

with look.panel("Temperature", "thermostat", "Seven days measured, up to three days forecast"):
    if week.empty and fc.empty:
        st.info("No weather is available for this city yet. The page will try again in a few minutes.")
    else:
        st.plotly_chart(charts.temperature(week, fc, city, ui.is_dark()), width="stretch", key="temperature")
        parts = ([f"Newest reading {age_text(week['observed_at'].max())}."] if len(week) else []) + ([f"Forecast downloaded {age_text(fc['retrieved_at'].max())}."] if len(fc) else [])
        st.caption("The airport and the city centre are different places, so the two lines need not meet. " + " ".join(parts))

if len(fc):
    with look.panel("Rain forecast", "rainy"):
        hours = fc[fc["metric"] == "precipitation_1h"]
        if hours["value"].sum() < 0.1:
            st.write(f"The model expects no rain in the next {len(hours)} hours.")
        else:
            st.plotly_chart(charts.rain(fc, city, ui.is_dark()), width="stretch", key="rain")
            st.caption("Open-Meteo model for the city centre. Local showers can differ a lot from it.")
