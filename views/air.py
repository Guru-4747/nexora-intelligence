"""Air quality: India's AQI from 24-hour averages, a PM2.5 forecast, and odd readings."""
import pandas as pd
import streamlit as st

from nexora import aqi, charts, live, ui
from nexora.ml import predict_air, train_air

NAMES = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2"}
city = ui.current_city()
now = pd.Timestamp.now("UTC")
st.title(f"{city.name} air quality")

saved, down = live.history("current", 5)
hours = saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)]
if down:
    ui.warn_if_down(["history"])
if hours.empty:
    st.info(f"No hourly air-quality averages are saved for {city.name}. " +
            ("There is no OpenAQ station within 25 km." if city.id == "salem" else
             "They arrive with the next collection."))
    st.stop()

stations = aqi.stations(hours, now)
rated = stations.dropna(subset=["aqi"]).copy()

st.subheader("AQI, last 24 hours")
if rated.empty:
    typical = int(stations["hours"].median()) if len(stations) else 0
    st.info(f"No station has enough data for an AQI right now. India's rule needs {aqi.MIN_HOURS} of the last 24 hours "
            f"for at least three pollutants, and a typical station here has {typical}. "
            "OpenAQ sometimes has gaps in its feed from Indian stations. The AQI returns once enough hours arrive.")
else:
    rated["aqi"] = rated["aqi"].astype(int)
    mean, worst = round(rated["aqi"].mean()), rated.loc[rated["aqi"].idxmax()]
    until = rated["until"].median()
    a, b, c = st.columns(3)
    for column, title, value, note in (
            (a, "City average", f"{mean} · {aqi.category(mean)}",
             f"Average of {len(rated)} stations, 24 hours to about {ui.clock(until, city)}"),
            (b, "Highest station", f"{worst['aqi']} · {worst['category']}",
             f"{worst['location_name']}, mainly {NAMES[worst['main']]}"),
            (c, "Main pollutant", NAMES[rated["main"].mode()[0]],
             f"Sets the AQI at {(rated['main'] == rated['main'].mode()[0]).sum()} of {len(rated)} stations")):
        with column.container(border=True, height="stretch"):
            st.metric(title, value)
            st.caption(note)
    st.caption("India's method: the worst of the pollutant scores, from 24-hour averages. We have PM2.5, PM10 and NO2. "
               "CPCB also uses ozone, carbon monoxide and others, so the official AQI can be higher. "
               "Check [CPCB](https://airquality.cpcb.gov.in/AQI_India/) for official values.")

    def describe(r) -> str:
        return (f"<b>{r.location_name}</b><br>AQI {r.value} · {r.category}<br>Mainly {NAMES[r.main]}"
                f"<br>24 hours to {ui.clock(r.until, city)}")

    st.plotly_chart(charts.station_map(saved.iloc[0:0], rated.assign(value=rated["aqi"]), city, ui.is_dark(),
                                       describe, scale="AQI"),
                    width="stretch", config={"scrollZoom": True}, key="aqi-map")
    st.dataframe(rated.sort_values("aqi", ascending=False).assign(main=rated["main"].map(NAMES))[
        ["location_name", "aqi", "category", "main", "pm25_24h", "pm10_24h", "no2_24h", "hours"]],
        hide_index=True, width="stretch", column_config={
            "location_name": "Station", "aqi": "AQI", "category": "Category", "main": "Main pollutant",
            "pm25_24h": st.column_config.NumberColumn("PM2.5 (µg/m³)", format="%.0f"),
            "pm10_24h": st.column_config.NumberColumn("PM10 (µg/m³)", format="%.0f"),
            "no2_24h": st.column_config.NumberColumn("NO2 (µg/m³)", format="%.0f"),
            "hours": "Hours of data"})
    left = len(stations) - len(rated)
    if left:
        st.caption(f"{left} more {'station has' if left == 1 else 'stations have'} too little data for an AQI.")

pm = hours[(hours["metric"] == "pm25_1h") & (hours["quality_flag"] == "ok")]
if len(pm):
    st.subheader("PM2.5 by the hour")
    pm = pm.assign(hour=pm["observed_at"].dt.floor("h"))
    pm = pm[pm["hour"] > pm["hour"].max() - pd.Timedelta(hours=72)]
    st.plotly_chart(charts.pollutant_day(pm, city, ui.is_dark()), width="stretch", key="pm-hours")

st.subheader("PM2.5 forecast")
meta = predict_air.info(city.id)
if meta is None:
    st.write(f"There is no forecast for {city.name}, because it has too little station data to learn from.")
else:
    fc, weather_down = predict_air.outlook(city, hours)
    if weather_down:
        ui.warn_if_down(["open_meteo"])
    if fc.empty:
        st.info("There are not enough recent station readings to make a forecast right now.")
    else:
        near, far = (fc[fc["horizon"] == h] for h in (9, 27))
        for column, title, value, tag, note in zip(
                st.columns(3), ("Newest reading", "In about 6 hours", "In about 24 hours"),
                (near["v0"].median(), near["best"].median(), far["best"].median()),
                (":blue-badge[Observed]", ":violet-badge[Forecast]", ":violet-badge[Forecast]"),
                (f"Middle of {len(near)} stations, about {ui.clock(near['t0'].median(), city)}",
                 f"About {ui.clock(near['time'].median(), city)}", f"About {ui.clock(far['time'].median(), city)}")):
            with column.container(border=True, height="stretch"):
                st.metric(title, f"{value:.0f} µg/m³")
                st.markdown(tag)
                st.caption(note)
        if len(near) < meta["stations"] / 3:
            st.warning(f"Only {len(near)} of {meta['stations']} stations have enough recent data for a forecast, so this may not "
                       f"represent all of {city.name}.")
        test = meta["test"]
        simple = [ahead for h, ahead in (("9", "6-hour"), ("27", "24-hour")) if meta["use"][h] != "model"]
        if simple:
            st.caption(f"For the {' and '.join(simple)} forecast a simpler method did better than the model in testing, "
                       "so that one is shown.")
        bias = [test[h][meta["use"][h]]["high_bias"] for h in ("9", "27")]
        worst = ("**It usually predicts too little when air is at its worst.** "
                 if all(b is not None and b < 0 for b in bias) else "")
        st.caption(f"In testing, the forecast for the middle of all stations missed by {test['9']['city'][meta['use']['9']]:.0f} "
                   f"µg/m³ about 6 hours ahead and {test['27']['city'][meta['use']['27']]:.0f} about 24 hours ahead. "
                   f"{worst}Not health advice or an official warning.")
        with st.expander("Forecast for each station"):
            wide = fc.pivot(index="name", columns="horizon", values="best") if fc["name"].is_unique else \
                fc.pivot_table(index="name", columns="horizon", values="best")
            wide = wide.join(near.groupby("name")["v0"].mean()).reset_index()
            st.dataframe(wide.rename(columns={"name": "Station", "v0": "Newest", 9: "In about 6 h", 27: "In about 24 h"})
                         [["Station", "Newest", "In about 6 h", "In about 24 h"]].round(0), hide_index=True, width="stretch")
    with st.expander("Model card: data, test results and limits"):
        st.markdown((train_air.MODELS / f"PM25_{city.id.upper()}.md").read_text().split("\n", 1)[1])

st.subheader("Unusual readings")
odd = predict_air.unusual(hours)
if odd.empty:
    st.write("No station has suddenly parted from the rest of the city in the last 6 hours.")
else:
    st.dataframe(pd.DataFrame([{
        "Station": r.station, "Hour": ui.clock(r.time, city), "Read (µg/m³)": round(r.value),
        "Expected (µg/m³)": round(r.expected), "City middle (µg/m³)": round(r.city)}
        for r in odd.itertuples()]), hide_index=True, width="stretch")
    st.caption("Could be a local source such as a fire or roadworks, or a faulty sensor. The app cannot tell which.")
