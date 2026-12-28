"""Charts. Colours come from a palette checked for colour blindness."""
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go

DARK = {"measured": "#3987e5", "forecast": "#d95926", "model": "#199e70", "muted": "#9db7e2", "ring": "#eaf2ff"}
INK = {False: DARK, True: DARK}   # the app has one look, so both are the same


def _local(times: pd.Series, tz: str) -> pd.Series:
    return times.dt.tz_convert(ZoneInfo(tz)).dt.tz_localize(None)


def _layout(fig, unit: str, height: int) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=36, b=0), hovermode="x unified", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      hoverlabel=dict(bgcolor="#07142e", bordercolor="#3b8bff"), font=dict(color="#cfe0ff"), bargap=0.35, barcornerradius=4,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0))
    fig.update_yaxes(title=unit, zeroline=False, gridcolor="#17305e")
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
                        line=dict(color=ink["measured"], width=2.5), fill="tozeroy", fillcolor="rgba(57,135,229,0.10)", hovertemplate="%{y:g} °C")
    if len(f):
        fig.add_scatter(x=_local(f["observed_at"], city.timezone), y=f["value"], mode="lines",
                        name="Forecast for the city centre",
                        line=dict(color=ink["forecast"], width=2, dash="dash"),
                        hovertemplate="%{y:.1f} °C")
    _mark_now(fig, city, ink)
    values = pd.concat([m["value"], f["value"]])
    fig = _layout(fig, "°C", 380)
    if len(values):   # the soft fill must not drag the axis down to 0
        fig.update_yaxes(range=[values.min() - 2, values.max() + 2])
    return fig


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
                    fillcolor="rgba(57,135,229,0.25)", name="Most stations", hoverinfo="skip")
    fig.add_scatter(x=x, y=q["mid"], mode="lines", name="Middle station",
                    line=dict(color=ink["measured"], width=2), hovertemplate="%{y:.0f} µg/m³")
    _layout(fig, "µg/m³", 320)
    fig.update_yaxes(rangemode="tozero")
    fig.update_xaxes(tickformat="%H:%M\n%d %b", dtick=6 * 3_600_000)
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


def saved_hours(grid: pd.DataFrame, names: dict, city, dark: bool) -> go.Figure:
    """A strip a source, a cell an hour. Missed hours also carry a cross, so colour is not the only sign."""
    ink = INK[dark]
    x = _local(grid.columns.to_series(), city.timezone)
    words = {1: "Saved", 0: "Nothing saved", -1: "Not collecting yet"}
    fig = go.Figure(go.Heatmap(
        z=grid.to_numpy(), x=x, y=[names[s] for s in grid.index], zmin=-1, zmax=1, showscale=False, xgap=2, ygap=6,
        colorscale=[[0, "#16284f"], [0.33, "#16284f"], [0.33, "#d95926"], [0.67, "#d95926"], [0.67, ink["model"]], [1, ink["model"]]],
        text=[[words[v] for v in row] for row in grid.to_numpy()], hovertemplate="%{y}, %{x|%d %b %H:%M}: %{text}<extra></extra>"))
    miss = [(x.iloc[j], names[s]) for i, s in enumerate(grid.index) for j in range(grid.shape[1]) if grid.iat[i, j] == 0]
    if miss:
        fig.add_scatter(x=[m[0] for m in miss], y=[m[1] for m in miss], mode="markers", hoverinfo="skip", showlegend=False,
                        marker=dict(symbol="x-thin", size=8, line=dict(width=2, color="#ffffff")))
    fig.update_layout(height=210, margin=dict(l=0, r=0, t=8, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#cfe0ff"))
    fig.update_xaxes(showgrid=False, tickformat="%d %b, %H:%M", dtick=6 * 3_600_000)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def gauge(share: float) -> go.Figure:
    """A half ring for a chance between 0 and 1."""
    fig = go.Figure(go.Indicator(mode="gauge+number", value=share * 100, number=dict(suffix="%", valueformat=".0f", font=dict(size=38, color="#ffffff")), gauge=dict(
        axis=dict(range=[0, 100], tickvals=[0, 50, 100], tickfont=dict(color="#9db7e2")), bar=dict(color="#22d3ee", thickness=0.9), bgcolor="#142a55", borderwidth=0)))
    fig.update_layout(height=170, margin=dict(l=30, r=36, t=22, b=6), paper_bgcolor="rgba(0,0,0,0)")
    return fig


def by_city(names: list[str], values: list, unit: str, color, places: int = 0) -> go.Figure:
    """One bar a city, with its value written on it."""
    fig = go.Figure(go.Bar(x=names, y=values, marker_color=color, text=[f"{v:.{places}f}" if v is not None and v == v else "No data" for v in values],
                           textposition="outside", cliponaxis=False, hovertemplate="%{x}: %{y:.1f} " + unit + "<extra></extra>"))
    _layout(fig, "", 250)
    top = max([v for v in values if v is not None and v == v] or [1])
    fig.update_yaxes(range=[0, max(top * 1.18, 1)], showticklabels=False, showgrid=False)
    fig.update_xaxes(tickformat=None, dtick=None, tickangle=0)
    return fig
