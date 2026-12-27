"""Weather: the last seven days measured, up to three days forecast."""
from zoneinfo import ZoneInfo

import streamlit as st

from nexora import charts, live, ui
from nexora.freshness import age_text

city = ui.current_city()
st.title(f"{city.name} weather")

week, week_down = live.measured_week(city)
fc, fc_down = live.forecast(city)
ui.warn_if_down([n for n, bad in (("metar", week_down), ("open_meteo", fc_down)) if bad])

st.subheader("Temperature")
if week.empty and fc.empty:
    st.info("No weather is available for this city yet. The page will try again in a few minutes.")
else:
    st.plotly_chart(charts.temperature(week, fc, city, ui.is_dark()), width="stretch", key="temperature")
    parts = []
    if len(week):
        parts.append(f"Newest reading {age_text(week['observed_at'].max())}.")
    if len(fc):
        parts.append(f"Forecast downloaded {age_text(fc['retrieved_at'].max())}.")
    st.caption("The airport and the city centre are different places, so the two lines need not meet. "
               + " ".join(parts))

if len(fc):
    st.subheader("Rain forecast")
    rain = fc[fc["metric"] == "precipitation_1h"]
    if rain["value"].sum() < 0.1:
        st.write(f"The model expects no rain in the next {len(rain)} hours.")
    else:
        st.plotly_chart(charts.rain(fc, city, ui.is_dark()), width="stretch", key="rain")
        st.caption("Open-Meteo model for the city centre. Local showers can differ a lot from it.")

    st.subheader("Day by day")
    local = fc.assign(day=fc["observed_at"].dt.tz_convert(ZoneInfo(city.timezone)).dt.strftime("%a %d %b"))
    table = local.pivot_table(index="day", columns="metric", values="value", sort=False,
                              aggfunc=["min", "max", "sum", "size"])
    st.dataframe({
        "Day": table.index,
        "Lowest (°C)": table[("min", "temperature")].round(0),
        "Highest (°C)": table[("max", "temperature")].round(0),
        "Rain (mm)": table[("sum", "precipitation_1h")].round(1),
        "Strongest wind (km/h)": table[("max", "wind_speed")].round(0),
        "Hours covered": table[("size", "temperature")],
    }, hide_index=True, width="stretch")
    st.caption("The first and last days cover only part of the day.")
