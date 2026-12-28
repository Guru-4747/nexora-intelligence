"""Charts and the station map. Colours come from a palette checked for colour blindness."""
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go

INK = {False: {"measured": "#257de0", "forecast": "#f47230", "model": "#00b894", "muted": "#666666", "ring": "#191919"},
       True: {"measured": "#338ced", "forecast": "#e76624", "model": "#00a888", "muted": "#9c9c9c", "ring": "#efefef"}}
RAMP = ["#b6d5f8", "#84b9f3", "#519ced", "#2370cd", "#1757ac", "#0e3d7e"]


def _local(times: pd.Series, tz: str) -> pd.Series:
    return times.dt.tz_convert(ZoneInfo(tz)).dt.tz_localize(None)


def _layout(fig, unit: str, height: int) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=36, b=0), hovermode="x unified",
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_yaxes(title=unit, zeroline=False)
    fig.update_xaxes(showgrid=False, tickformat="%d %b", dtick=86_400_000)
    return fig


def temperature(week: pd.DataFrame, fc: pd.DataFrame, city, dark: bool) -> go.Figure:
    ink, fig = INK[dark], go.Figure()
    m, f = week[week["metric"] == "temperature"], fc[fc["metric"] == "temperature"]
    if len(m):
        # Break the line where readings are missing instead of drawing across the gap.
        s = m.set_index("observed_at")["value"]
        gaps = s.index[1:][s.index[1:] - s.index[:-1] > pd.Timedelta(hours=3)]
        for g in gaps:
            s.loc[g - pd.Timedelta(minutes=1)] = None
        s = s.sort_index()
        fig.add_scatter(x=_local(s.index.to_series(), city.timezone), y=s, mode="lines",
                        name="Measured at the airport", connectgaps=False,
                        line=dict(color=ink["measured"], width=2), hovertemplate="%{y:g} °C")
    if len(f):
        fig.add_scatter(x=_local(f["observed_at"], city.timezone), y=f["value"], mode="lines",
                        name="Forecast for the city centre",
                        line=dict(color=ink["forecast"], width=2, dash="dash"),
                        hovertemplate="%{y:.1f} °C")
    _mark_now(fig, city, ink)
    return _layout(fig, "°C", 380)


def _mark_now(fig: go.Figure, city, ink: dict) -> None:
    now = pd.Timestamp.now(ZoneInfo(city.timezone)).tz_localize(None)
    fig.add_shape(type="line", x0=now, x1=now, y0=0, y1=1, yref="paper",
                  line=dict(color=ink["muted"], width=1, dash="dot"))
    fig.add_annotation(x=now, y=1, yref="paper", text="Now", showarrow=False, xanchor="right",
                       xshift=-4, font=dict(color=ink["muted"]))


def model_forecast(result, city, dark: bool) -> go.Figure:
    """Three days back and 24 hours ahead."""
    ink, fig = INK[dark], go.Figure()
    d = result.hours[(result.hours.index > result.now - pd.Timedelta(days=3))
                     & (result.hours.index <= result.now + pd.Timedelta(hours=24))]
    x = _local(d.index.to_series(), city.timezone)
    for column, name, color, dash in (("temp", "Measured", "measured", "solid"),
                                      ("fc_temp", "Raw forecast", "forecast", "dot"),
                                      ("best", "Model", "model", "dash")):
        fig.add_scatter(x=x, y=d[column], mode="lines", name=name, connectgaps=False,
                        line=dict(color=ink[color], width=2, dash=dash), hovertemplate="%{y:.1f} °C")
    _mark_now(fig, city, ink)
    return _layout(fig, "°C", 380)


def rain_chance(ahead: pd.DataFrame, city, dark: bool) -> go.Figure:
    fig = go.Figure(go.Bar(x=_local(ahead.index.to_series(), city.timezone), y=ahead["rain_p"],
                           marker_color=INK[dark]["model"], hovertemplate="%{y:.0%}<extra></extra>"))
    _layout(fig, "", 240)
    fig.update_yaxes(range=[0, max(0.5, min(1, ahead["rain_p"].max() * 1.1))], tickformat=".0%")
    fig.update_xaxes(tickformat="%H:%M\n%d %b", dtick=3 * 3_600_000)
    return fig


def rain(fc: pd.DataFrame, city, dark: bool) -> go.Figure:
    f = fc[fc["metric"] == "precipitation_1h"]
    fig = go.Figure(go.Bar(x=_local(f["observed_at"], city.timezone), y=f["value"],
                           marker_color=INK[dark]["forecast"], hovertemplate="%{y:.1f} mm<extra></extra>"))
    return _layout(fig, "mm in the hour", 260)


def pollutant_day(hours: pd.DataFrame, city, dark: bool) -> go.Figure:
    """Middle station value each hour, with the range that covers most stations."""
    ink, g = INK[dark], hours.groupby("hour")["value"]
    q = pd.DataFrame({"low": g.quantile(0.1), "mid": g.median(), "high": g.quantile(0.9)}).asfreq("h")
    x, fig = _local(q.index.to_series(), city.timezone), go.Figure()
    fig.add_scatter(x=x, y=q["high"], mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=x, y=q["low"], mode="lines", line=dict(width=0), fill="tonexty",
                    fillcolor="rgba(37,125,224,0.18)", name="Most stations", hoverinfo="skip")
    fig.add_scatter(x=x, y=q["mid"], mode="lines", name="Middle station",
                    line=dict(color=ink["measured"], width=2), hovertemplate="%{y:.0f} µg/m³")
    _layout(fig, "µg/m³", 320)
    fig.update_yaxes(rangemode="tozero")
    fig.update_xaxes(tickformat="%H:%M\n%d %b", dtick=6 * 3_600_000)
    return fig


def station_map(df: pd.DataFrame, pm25: pd.DataFrame, city, dark: bool, describe, place=None,
                scale: str = "PM2.5<br>µg/m³") -> go.Figure:
    ink, fig = INK[dark], go.Figure()
    if len(pm25):
        fig.add_scattermap(lat=pm25["latitude"], lon=pm25["longitude"], mode="markers",
                           marker=dict(size=19, color=ink["ring"]), hoverinfo="skip", showlegend=False)
        fig.add_scattermap(
            lat=pm25["latitude"], lon=pm25["longitude"], mode="markers", name="PM2.5 station",
            marker=dict(size=15, color=pm25["value"], colorscale=RAMP[::-1] if dark else RAMP,
                        colorbar=dict(title=scale, thickness=12, len=0.8)),
            text=[describe(r) for r in pm25.itertuples()], hovertemplate="%{text}<extra></extra>",
            showlegend=False)
    airport = df[(df["source"] == "metar") & (df["metric"] == "temperature")]
    if len(airport):
        a = airport.iloc[-1]
        fig.add_scattermap(lat=[a["latitude"]], lon=[a["longitude"]], mode="markers",
                           marker=dict(size=19, color=ink["ring"]), hoverinfo="skip", showlegend=False)
        fig.add_scattermap(
            lat=[a["latitude"]], lon=[a["longitude"]], mode="markers", name="Airport weather station",
            marker=dict(size=15, color=ink["forecast"]),
            text=[describe(a)], hovertemplate="%{text}<extra></extra>", showlegend=False)
    if place is not None:
        for size, color in ((25, ink["ring"]), (19, ink["model"])):
            fig.add_scattermap(lat=[place.latitude], lon=[place.longitude], mode="markers",
                               marker=dict(size=size, color=color), text=[f"<b>{place.name}</b>"],
                               hovertemplate="%{text}<extra></extra>", showlegend=False)
        centre, points = place, pm25
    else:
        centre, points = city, pd.concat([pm25, airport])
    lats = [*points["latitude"], centre.latitude]
    lons = [*points["longitude"], centre.longitude]
    span = max(max(lats) - min(lats), max(lons) - min(lons), 0.08)
    zoom = (12 if place is not None and span <= 0.08 else 10.8 if place is not None and span < 0.15
            else 9.6 if span < 0.3 else 9.0 if span < 0.45 else 8.6)
    fig.update_layout(
        height=460, margin=dict(l=0, r=0, t=0, b=0),
        map=dict(style="carto-darkmatter" if dark else "carto-positron", zoom=zoom,
                 center=dict(lat=(max(lats) + min(lats)) / 2, lon=(max(lons) + min(lons)) / 2)))
    return fig


def flood_map(df: pd.DataFrame, shapes: dict, points, city, dark: bool, flood, listed_by: str = "",
              rain_label: str = "With the rain forecast") -> go.Figure:
    """Areas coloured by the column shown, with reasons on hover."""
    ink, text = INK[dark], []
    for r in df.itertuples():
        why = "".join(f"<br>• {w}" for w in flood.reasons(r))
        listed = f"<br>{listed_by} listed {r.reported} flood point{'s' if r.reported > 1 else ''} here" if r.reported else ""
        rain = "" if r.shown == r.score else f"<br>{rain_label}: {r.shown}"
        text.append(f"<b>Terrain score {r.score}</b> ({flood.band(r.score).lower()}){rain}{why}{listed}")
    fig = go.Figure(go.Choroplethmap(
        geojson=shapes, locations=df["cell"], z=df["shown"], zmin=0, zmax=100, text=text,
        hovertemplate="%{text}<extra></extra>", colorscale=RAMP[::-1] if dark else RAMP,
        marker=dict(opacity=0.65, line=dict(width=0)), selected=dict(marker=dict(opacity=1)),
        unselected=dict(marker=dict(opacity=0.5)), colorbar=dict(title="Score", thickness=12, len=0.8)))
    if points is not None:
        for size, color in ((10, ink["ring"]), (7, ink["forecast"])):
            fig.add_scattermap(lat=points["lat"], lon=points["lon"], mode="markers", showlegend=False,
                               marker=dict(size=size, color=color), hoverinfo="skip",
                               unselected=dict(marker=dict(opacity=1)))
    fig.update_layout(height=560, margin=dict(l=0, r=0, t=0, b=0), clickmode="event+select",
                      map=dict(style="carto-darkmatter" if dark else "carto-positron", zoom=9.7,
                               center=dict(lat=float(df["lat"].mean()), lon=float(df["lon"].mean()))))
    return fig


def before_after(before: pd.Series, after: pd.Series, city, dark: bool, unit: str) -> go.Figure:
    ink, fig = INK[dark], go.Figure()
    for s, name, color, dash in ((before, "Today's forecast", ink["measured"], None),
                                 (after, "Simulated", ink["forecast"], "dash")):
        fig.add_scatter(x=_local(s.index.to_series(), city.timezone), y=s, mode="lines", name=name,
                        line=dict(color=color, width=2, dash=dash), hovertemplate=f"%{{y:.0f}} {unit}")
    fig = _layout(fig, unit, 320)
    fig.update_xaxes(tickformat="%H:%M<br>%d %b", dtick=None, nticks=8)
    return fig
