"""Words, cards and helpers shared by the pages."""
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from nexora import flood, look, maps
from nexora.config import City, load_cities
from nexora.freshness import age_text, badge

SOURCE = {"metar": "Airport METAR", "open_meteo": "Open-Meteo", "openaq": "OpenAQ", "openaq_hours": "OpenAQ hourly averages",
          "history": "The saved history on GitHub"}
TYPE = {"observed": "Observed", "model_estimate": "Model estimate", "forecast": "Forecast"}
METRIC = {
    "temperature": "Temperature", "dew_point": "Dew point", "humidity": "Humidity",
    "wind_speed": "Wind speed", "pressure": "Pressure", "rain_reported": "Rain falling",
    "precipitation_15min": "Rain in last 15 min", "precipitation_1h": "Rain in 1 hour",
    "pm25": "PM2.5", "pm10": "PM10", "no2": "NO2"}
STATUS_COLOR = {"Live": "green", "Delayed": "orange", "Stale": "gray", "Unavailable": "gray"}
TYPE_COLOR = {"observed": "blue", "model_estimate": "violet", "forecast": "violet"}


def current_city() -> City:
    cities = {c.name: c for c in load_cities()}
    return cities.get(st.session_state.get("city"), load_cities()[0])


def is_dark() -> bool:
    return True   # the app has one look


def value_text(metric: str, value: float, unit: str) -> str:
    if metric == "rain_reported":
        return "Yes" if value else "No"
    return f"{value:g} {unit}"


def clock(when, city: City) -> str:
    local = when.astimezone(ZoneInfo(city.timezone))
    today = pd.Timestamp.now(ZoneInfo(city.timezone)).date()
    return local.strftime("%H:%M") if local.date() == today else local.strftime("%d %b, %H:%M")


LOOK = {   # colour, icon and picture for each reading
    "temperature": ("amber", "thermostat", "city"), "humidity": ("cyan", "humidity_percentage", "water"), "wind_speed": ("blue", "air", "wind"),
    "rain_reported": ("blue", "rainy", "rain"), "precipitation_15min": ("blue", "rainy", "rain"), "precipitation_1h": ("blue", "rainy", "rain"),
    "pm25": ("violet", "blur_on", "haze"), "pm10": ("amber", "grain", "haze"), "no2": ("green", "local_shipping", "city"), "aqi": ("amber", "masks", "haze")}


def tags(status: str = "", data_type: str = "") -> str:
    out = f":{STATUS_COLOR[status]}-badge[{status}]" if status else ""
    return out + (f" :{TYPE_COLOR[data_type]}-badge[{TYPE[data_type]}]" if data_type else "")


def card(column, title: str, value: str, status: str, data_type: str = "", note: str = "", metric: str = "", chart=None) -> None:
    metric = metric or next((k for k, v in METRIC.items() if v == title), "")
    tone, icon, art = LOOK.get(metric, ("blue", "", ""))
    look.tile(column, title, value, tone, icon, art, tags(status, data_type), note, chart)


def trend(df: pd.DataFrame, source: str, metric: str, hours: int = 24) -> list[float]:
    """The middle value of each of the last hours, oldest first, for the small line on a card."""
    d = df[(df["source"] == source) & (df["metric"] == metric) & (df["quality_flag"] == "ok")
           & (df["observed_at"] > pd.Timestamp.now("UTC") - pd.Timedelta(hours=hours))]
    return d.groupby(d["observed_at"].dt.floor("h"))["value"].median().tolist() if len(d) else []


def reading_card(column, df: pd.DataFrame, source: str, metric: str, city: City, chart=None) -> None:
    rows = df[(df["source"] == source) & (df["metric"] == metric)]
    if rows.empty:
        card(column, METRIC[metric], "No data", "Unavailable", note=f"{SOURCE[source]} has not reported")
        return
    r = rows.iloc[-1]
    value = round(r["value"]) if metric in ("humidity", "wind_speed") else r["value"]
    card(column, METRIC[metric], value_text(metric, value, r["unit"]),
         badge(source, r["observed_at"]), r["data_type"],
         f"{r['location_name']}  \n{SOURCE[source]}, {clock(r['observed_at'], city)} ({age_text(r['observed_at'])})", metric, chart)


def usable_stations(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Station readings from the last 24 hours that passed the checks."""
    cutoff = pd.Timestamp.now("UTC") - pd.Timedelta(hours=24)
    return df[(df["source"] == "openaq") & (df["metric"] == metric)
              & (df["quality_flag"] == "ok") & (df["observed_at"] > cutoff)]


def station_card(column, df: pd.DataFrame, metric: str, city: City, chart=None) -> None:
    rows = usable_stations(df, metric)
    if rows.empty:
        card(column, METRIC[metric], "No data", "Unavailable",
             note=f"No station within {city.search_radius_km:g} km reported in 24 hours")
        return
    unit = rows["unit"].mode()[0]
    rows = rows[rows["unit"] == unit]
    typical = rows["observed_at"].sort_values().iloc[(len(rows) - 1) // 2]
    n = len(rows)
    spread = (f"Middle of {n} stations, {rows['value'].min():.0f} to {rows['value'].max():.0f}"
              if n > 1 else rows.iloc[0]["location_name"])
    card(column, METRIC[metric], f"{rows['value'].median():.0f} {unit}", badge("openaq", typical),
         "observed", f"{spread}  \nOpenAQ, {'typically ' if n > 1 else ''}"
                     f"{clock(typical, city)} ({age_text(typical)})", metric, chart)


def warn_if_down(down: list[str]) -> None:
    if down:
        names = " and ".join(SOURCE[d] for d in down)
        st.warning(f"{names} did not answer. Showing the last saved values with their real age.")


def flood_badge(city: City) -> str:
    return ":green-badge[Checked]" if flood.checked(city.id) else ":orange-badge[Experimental]"


def flood_card(row, title: str, city: City) -> None:
    """One area's score, the reasons, and any listed flood points."""
    meta = flood.info(city.id)
    with st.container(border=True):
        st.markdown(f"**{title}: {row.score} out of 100** ({flood.band(row.score).lower()}) {flood_badge(city)}")
        why = flood.reasons(row)
        st.write(("Main reasons: " + "; ".join(why) + ".") if why else "No factor here is well above the city's average.")
        if row.reported:
            st.write(f"{meta['list']['by']} listed {row.reported} flood point{'s' if row.reported > 1 else ''} here in "
                     f"{meta['list']['year']}" + (f", {row.severe} of them severe." if row.severe else "."))


def airport_point(df: pd.DataFrame, city: City) -> list[dict]:
    a = df[(df["source"] == "metar") & (df["metric"] == "temperature")]
    if a.empty:
        return []
    r = a.iloc[-1]
    return [maps.point(r["latitude"], r["longitude"], r["location_name"], "Airport weather station",
                       [f"Temperature: {r['value']:g} °C", f"{clock(r['observed_at'], city)} ({age_text(r['observed_at'])})"],
                       {"text": f"{r['value']:.0f}°", "color": "#f47230", "ink": "#191919"})]


def pm_points(stations: pd.DataFrame, city: City) -> list[dict]:
    return [maps.point(r.latitude, r.longitude, r.location_name, "Air-quality station",
                       [f"PM2.5: {r.value:g} {r.unit}", f"{clock(r.observed_at, city)} ({age_text(r.observed_at)})"],
                       maps.pm_look(r.value)) for r in stations.itertuples()]


PM_LEGEND = [(maps.pm_color(v)[0], t) for v, t in ((20, "PM2.5 up to 30"), (45, "31 to 60"), (75, "61 to 90"), (100, "91 to 120"), (200, "121 to 250"), (300, "Over 250"))]
AQI_LEGEND = [(c, name) for name, c in maps.AQI_COLORS.items()]


def area_table(top: pd.DataFrame, city: City, before: pd.Series | None = None, after: pd.Series | None = None) -> pd.DataFrame:
    """Named areas with their score, the reasons and what is inside them. before and after: scores by cell."""
    rows = []
    for i, r in enumerate(top.itertuples(index=False), 1):
        p = maps.places(city.id)["areas"][r.cell]
        scores = {"Score": r.score} if before is None else {"Today": before[r.cell], "Your scenario": after[r.cell]}
        rows.append({"No.": i, "Place": r.name, **scores, "Listed flood points": r.reported,
                     "Hospitals and clinics": len(p["hospitals"]), "Stations": ", ".join(p["stations"]) or "None",
                     "Schools": p["schools"], "Underpasses": p["underpasses"], "Why": "; ".join(flood.reasons(r))})
    return pd.DataFrame(rows)


def suggest(box, label: str, options, key: str, example: str = "", **kw) -> str:
    """A box that suggests names as you type, and still accepts anything else."""
    now = (st.session_state.get(key) or "").strip()
    st.session_state[key] = now or None
    options = list(options)
    if now and now not in options:
        options.insert(0, now)
    return (box.selectbox(label, options, index=None, key=key, accept_new_options=True,
                          placeholder=f"Start typing, for example {example}" if example else "Start typing", **kw) or "").strip()
