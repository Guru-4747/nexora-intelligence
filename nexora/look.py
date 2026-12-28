"""How the app looks: colours, cards, panels, the sidebar and the bar at the top. No data is worked out here,
except the short list of things worth noticing."""
import base64
import html
import re
from functools import lru_cache
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from nexora import aqi, flood, live
from nexora.config import ROOT, City, load_cities
from nexora.freshness import age_text, badge

TONES = {"blue": "#3b8bff", "cyan": "#22d3ee", "green": "#34d399", "amber": "#ffb020", "red": "#ff5a52", "violet": "#9b7bff"}
ART = ("city", "rain", "haze", "wind", "water", "land", "road", "net")


def _file(name: str) -> str:
    return (ROOT / f"assets/{name}.svg").read_text(encoding="utf-8")


def _uri(name: str) -> str:
    return "data:image/svg+xml," + quote(_file(name), safe="/:=(), ")


@lru_cache
def css() -> str:
    tones = "".join(f'[class*="st-key-tile-{n}-"]{{--tone:{c}}}' for n, c in TONES.items())
    art = "".join(f'[class*="st-key-tile-"][class*="-{a}--"]{{--art:url("{_uri(f"card-{a}")}")}}' for a in ART)
    return tones + art + """
:root{--line:#1d3766;--glow:0 0 0 1px #2f7bff40,0 0 22px #1f6fff2e;--soft:#9db7e2}
.stApp{background:radial-gradient(1100px 600px at 75% -10%,#0b2a66 0%,transparent 60%),radial-gradient(900px 500px at 10% 110%,#0a2355 0%,transparent 60%),#030b1e}
/* Streamlit's own header is see-through and lies over our bar, so clicks must pass through it, except on its buttons. */
[data-testid=stHeader],[data-testid=stHeader] *{background:transparent;pointer-events:none}
[data-testid=stHeader] button,[data-testid=stHeader] button *,[data-testid=stHeader] a{pointer-events:auto}
[data-testid=stMainBlockContainer]{padding:2.9rem 1.6rem 2rem;max-width:1680px}
h1{font-size:1.65rem!important;padding:.1rem 0 .55rem!important}
h2{font-size:1.3rem!important}
h3{font-size:1.08rem!important;padding:.35rem 0 .2rem!important}
[data-testid=stCaptionContainer]{opacity:1!important}
[data-testid=stCaptionContainer] p,[data-testid=stCaptionContainer] li{color:#a9bfe6;font-size:.84rem}

/* sidebar */
[data-testid=stSidebar]{background:linear-gradient(180deg,#020817 0%,#041030 70%,#061a45 100%)}
[data-testid=stSidebarHeader]{height:auto;padding:1.1rem 1rem .4rem;justify-content:center}
[data-testid=stSidebarHeader] img[data-testid=stSidebarLogo]{height:7.6rem;max-width:100%;margin:0 auto;filter:drop-shadow(0 0 14px #2f9bff66)}
[data-testid=stSidebarNav] a{border-radius:.8rem;padding:.34rem .85rem;margin:0;border:1px solid transparent;transition:background .15s,border-color .15s}
[data-testid=stSidebarNav] a span{color:#c9dcfb;font-size:.98rem}
[data-testid=stSidebarNav] a [data-testid=stIconMaterial]{color:#8fb7ff;font-size:1.35rem}
[data-testid=stSidebarNav] a:hover{background:#0d2350;border-color:#1d3f7d}
[data-testid=stSidebarNav] a[aria-current=page]{background:linear-gradient(90deg,#0f4fd6,#0a2f86);border-color:#3b8bff;box-shadow:0 0 18px #1f6fff80,inset 0 0 12px #5aa2ff40}
[data-testid=stSidebarNav] a[aria-current=page] span{color:#fff;font-weight:600}
[data-testid=stSidebarNav] a[aria-current=page] [data-testid=stIconMaterial]{color:#7ff0ff}
[data-testid=stSidebarUserContent]{padding:0 0 0}
.nx-sky{margin:0 -1rem;position:relative}
.nx-sky img{display:block;width:100%;-webkit-mask:linear-gradient(180deg,transparent,#000 35%);mask:linear-gradient(180deg,transparent,#000 35%)}
.nx-say{margin:-1.6rem .9rem 1rem;position:relative;padding:.7rem 1rem;border-radius:.9rem;border:1px solid #2f7bff;background:#04112eee;box-shadow:0 0 16px #1f6fff66;font-weight:600;line-height:1.35;color:#eaf2ff}

/* cards and panels */
[class*="st-key-tile-"]{position:relative;overflow:hidden;gap:.3rem;padding:.85rem 1rem!important;border-radius:1rem!important;border:1px solid color-mix(in srgb,var(--tone) 60%,transparent)!important;
 background:linear-gradient(135deg,color-mix(in srgb,var(--tone) 17%,#07142e) 0%,#07142e 62%)!important;box-shadow:0 0 18px color-mix(in srgb,var(--tone) 20%,transparent),inset 0 1px 0 #ffffff14}
[class*="st-key-tile-"]::after{content:"";position:absolute;inset:0;background:var(--art) right bottom/62% auto no-repeat;opacity:.34;pointer-events:none}
[class*="st-key-tile-"]>*{position:relative;z-index:1}
[class*="st-key-tile-"] [data-testid=stMetricValue]{font-size:1.65rem;font-weight:700;color:#fff;line-height:1.25}
[class*="st-key-tile-"] [data-testid=stMetricLabel]{color:#dbe8ff}
[class*="st-key-tile-"] [data-testid=stMetricIcon]{color:var(--tone);font-size:1.5rem;filter:drop-shadow(0 0 6px var(--tone))}
[class*="st-key-tile-"] [data-testid=stElementContainer]:has(.nx-spark){position:absolute;right:.9rem;top:.8rem;width:min(38%,9rem);z-index:0;pointer-events:none}
.nx-spark{display:block;width:100%;height:3.4rem;overflow:visible;filter:drop-shadow(0 0 5px color-mix(in srgb,var(--tone) 70%,transparent))}
.nx-ico{width:1.05rem;height:1.05rem}
[class*="st-key-panel-"]{padding:1rem 1.1rem 1.1rem!important;border-radius:1rem!important;border:1px solid var(--line)!important;background:linear-gradient(180deg,#0a1a3b,#06112a)!important;box-shadow:0 0 0 1px #2f7bff1f,0 10px 30px #00000059}
.nx-head{display:flex;align-items:center;gap:.6rem;margin:0;color:#fff;font-weight:600;font-size:1.06rem}
.nx-head small{margin-left:auto;color:var(--soft);font-weight:400;font-size:.82rem}
[class*="st-key-hero-"]{padding:.9rem 1.2rem!important;border-radius:1rem!important;border:1px solid transparent!important;background:linear-gradient(100deg,#0c3a4d,#101f52 45%,#341a63) padding-box,linear-gradient(100deg,#22d3ee,#3b8bff 50%,#a26bff) border-box!important;box-shadow:0 0 24px #3b6bff40}
[data-testid=stExpander] details{border-color:var(--line);background:#07142e;border-radius:.9rem}
[data-testid=stIFrame],iframe{border-radius:.9rem}

/* the bar at the top */
.st-key-topbar{align-items:center;border-bottom:1px solid #14294f;padding-bottom:.8rem;margin-bottom:.2rem}
.nx-pills{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center}
.nx-pill{display:inline-flex;align-items:center;gap:.5rem;padding:.42rem .95rem;border-radius:2rem;border:1px solid #234a8c;background:#071633;color:#eaf2ff;font-size:.95rem;white-space:nowrap}
.nx-pill i{width:.62rem;height:.62rem;border-radius:50%;background:var(--c,#34d399);box-shadow:0 0 10px var(--c,#34d399)}
.st-key-topbar [role=group],.st-key-topbar button{border-radius:2rem;background:#071633;border-color:#234a8c}
.st-key-topbar [role=group]{padding-left:.5rem}
.st-key-topbar [role=group] button{background:none}

/* controls */
button[kind=primary],button[kind=primaryFormSubmit]{background:linear-gradient(90deg,#1f8bff,#7a4dff)!important;border:1px solid #6fb0ff!important;box-shadow:0 0 16px #3b6bff66;color:#fff!important}
button[kind=secondary]{background:#0a1c40;border-color:#234a8c}
button[kind=secondary]:hover{border-color:#5aa2ff;color:#fff}
[data-testid=stChatMessage]{background:#0a1a3b;border:1px solid var(--line);border-radius:1rem;padding:1rem}
[data-testid=stAlert]{border-radius:.9rem}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid #7ff0ff!important;outline-offset:2px}
h5 small,h5 small *,h5 [data-heading-text]>span:not([role=img]),h5 [data-heading-text]>span:not([role=img]) *{color:var(--soft)!important;font-weight:400!important}
@media (min-width:901px){[data-testid=stLayoutWrapper]:has(>.st-key-ask-side){position:sticky;top:1rem}}

/* small pieces of our own */
.nx-list{display:grid;gap:.65rem}
.nx-row{display:grid;grid-template-columns:1fr auto;gap:.15rem .7rem;font-size:.93rem;color:#dfeaff}
.nx-row b{color:var(--c,#fff)}
.nx-row small{grid-column:1/-1;color:var(--soft);font-size:.8rem;line-height:1.35}
.nx-bar{grid-column:1/-1;height:.45rem;border-radius:1rem;background:#142a55;overflow:hidden}
.nx-bar i{display:block;height:100%;border-radius:1rem;background:var(--c,linear-gradient(90deg,#3b8bff,#22d3ee));box-shadow:0 0 8px var(--c,#22d3ee)}
.nx-chips{display:flex;flex-wrap:wrap;gap:.45rem;align-items:center;color:var(--soft)}
.nx-chip{display:inline-flex;gap:.4rem;align-items:center;padding:.22rem .7rem;border-radius:2rem;border:1px solid #1f7a5c;background:#07291f;color:#a7f3d0;font-size:.86rem}
.nx-chip.b{border-color:#2a57a6;background:#0a1f47;color:#cfe2ff}
.nx-cities{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:.8rem}
.nx-city{border:1px solid var(--line);border-radius:.9rem;padding:.8rem .9rem;background:linear-gradient(135deg,#0e2656,#07142e 70%);position:relative;overflow:hidden}
.nx-city h4{margin:0;padding:0;font-size:1.05rem;color:#fff;display:flex;justify-content:space-between;align-items:center}
.nx-city p{margin:.45rem 0 .5rem;color:#eaf2ff}
.nx-tag{font-size:.74rem;font-weight:600;padding:.1rem .55rem;border-radius:1rem;border:1px solid var(--c);color:var(--c);background:color-mix(in srgb,var(--c) 14%,transparent)}
.nx-scale{height:.7rem;border-radius:1rem;margin:.2rem 0}
.nx-ends{display:flex;justify-content:space-between;font-size:.8rem;color:var(--soft)}
.nx-flow{display:grid;grid-template-columns:repeat(5,1fr);gap:1.6rem}
.nx-flow div{position:relative;border:1px solid var(--c,#2a57a6);border-radius:.9rem;background:#081a3c;padding:.75rem .85rem;color:#dfeaff;font-size:.86rem;line-height:1.4}
.nx-flow div b{display:block;color:#fff;font-size:.96rem;margin-bottom:.25rem}
.nx-flow div:not(:last-child)::after{content:"→";position:absolute;right:-1.35rem;top:50%;translate:0 -50%;color:#5aa2ff;font-size:1.2rem}
@media (max-width:640px){.nx-when{display:none}.st-key-topbar{gap:.6rem}.st-key-topbar>*{flex-grow:1}.st-key-topbar>*:has(.nx-pills){flex-basis:100%}.nx-pill{width:100%;justify-content:center}}
@media (max-width:900px){.nx-flow{grid-template-columns:1fr}.nx-flow div:not(:last-child)::after{content:"↓";right:50%;top:auto;bottom:-1.55rem;translate:50% 0}[data-testid=stMainBlockContainer]{padding:3.2rem .9rem 2rem}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""


def apply() -> None:
    st.html(f"<style>{css()}</style>")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def tile(column, title: str, value: str, tone: str = "blue", icon: str = "", art: str = "", tags: str = "", note: str = "",
         chart=None, key: str = ""):
    """One glowing card. chart: recent values, drawn as a small line. Two are needed for a line."""
    with column.container(border=True, height="stretch", key=f"tile-{tone}-{art or 'none'}--{slug(title)}{'-' + key if key else ''}") as box:
        st.metric(title, value, icon=f":material/{icon}:" if icon else None, )
        if chart is not None:
            spark(chart, TONES[tone])
        if tags:
            st.markdown(tags)
        if note:
            st.caption(note)
    return box


def _img(svg: str, kind: str) -> str:
    """A drawing as an image. Streamlit removes drawings written straight into the page."""
    return f'<img class="{kind}" alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def spark(values, color: str) -> None:
    """A small line of recent values, with a dot on the newest. It shows the shape only; the number is on the card."""
    v = [float(x) for x in values if pd.notna(x)]
    if len(v) < 3:
        return
    low, high = min(v), max(v)
    at = [(i * 100 / (len(v) - 1), 34 - (28 * (x - low) / (high - low) if high > low else 8)) for i, x in enumerate(v)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in at)
    st.html(_img(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 104 40" preserveAspectRatio="none"><polygon points="0,40 {line} 100,40" fill="{color}" opacity=".18"/>'
                 f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
                 f'<ellipse cx="{at[-1][0]:.1f}" cy="{at[-1][1]:.1f}" rx="1.7" ry="2.8" fill="#fff"/></svg>', "nx-spark"))


def panel(title: str, icon: str = "", side: str = "", key: str = "", where=st):
    """A titled box. Use it with `with`."""
    box = where.container(border=True, key=f"panel-{key or slug(title)}")
    with box:
        head(title, icon, side)
    return box


def head(title: str, icon: str = "", side: str = "") -> None:
    st.markdown(f"##### {f':material/{icon}: ' if icon else ''}{title}" + (f" :small[:gray[{side}]]" if side else ""))


def rows(items: list[dict]) -> None:
    """Lines with a value, an optional bar (0 to 100) and an optional note."""
    out = []
    for r in items:
        c = f' style="--c:{r["color"]}"' if r.get("color") else ""
        bar = f'<span class="nx-bar"><i style="width:{min(max(r["bar"], 0), 100):.0f}%"></i></span>' if r.get("bar") is not None else ""
        note = f"<small>{html.escape(r['note'])}</small>" if r.get("note") else ""
        out.append(f'<div class="nx-row"{c}><span>{html.escape(r["name"])}</span><b>{html.escape(str(r["value"]))}</b>{bar}{note}</div>')
    st.html(f'<div class="nx-list">{"".join(out)}</div>')


def chips(items: list[str], arrows: bool = True, kind: str = "") -> None:
    st.html(f'<div class="nx-chips">{(" → " if arrows else " ").join(f"<span class=\'nx-chip {kind}\'>{html.escape(x)}</span>" for x in items)}</div>')


def scale(colors: list[str], low: str, middle: str, high: str) -> None:
    st.html(f'<div class="nx-scale" style="background:linear-gradient(90deg,{",".join(colors)})"></div>'
            f'<div class="nx-ends"><span>{low}</span><span>{middle}</span><span>{high}</span></div>')


def sidebar() -> None:
    st.logo(_file("logo"), icon_image=_file("icon"), size="large")
    src = "data:image/svg+xml;base64," + base64.b64encode(_file("skyline").encode()).decode()
    st.sidebar.html(f'<div class="nx-sky"><img src="{src}" alt=""></div><div class="nx-say">Smarter cities.<br>A safer tomorrow.</div>')


# The bar at the top -----------------------------------------------------------------------------------------------

_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#8fb7ff" stroke-width="1.8">'
CLOCK = _img(_SVG + '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>', "nx-ico")
CALENDAR = _img(_SVG + '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/></svg>', "nx-ico")


def notices(city: City) -> list[tuple[str, str]]:
    """Things worth noticing right now, from the app's own data. (level, sentence). Not official warnings."""
    out, now = [], pd.Timestamp.now("UTC")
    everything, down = live.snapshot()
    names = {"metar": "Airport reports", "open_meteo": "Open-Meteo", "history": "The saved history"}
    out += [("red", f"{names[d]} did not answer, so some values are saved ones.") for d in down]
    f, _ = live.forecast(city)
    mm, covered = flood.rain_ahead(f, now)
    if covered >= 20 and mm >= 15.6:   # the start of moderate rain in India's classes
        out.append(("amber" if mm < 64.5 else "red", f"{mm:.0f} mm of rain is forecast in {city.name} in the next 24 hours."))
    t = f[(f["metric"] == "temperature") & (f["observed_at"] <= now + pd.Timedelta(hours=24))]["value"]
    if len(t) and t.max() >= 40:
        out.append(("amber", f"{city.name} is forecast to reach {t.max():.0f} °C in the next 24 hours."))
    saved, _ = live.history("current", 5)
    rated = aqi.stations(saved[(saved["source"] == "openaq_hours") & (saved["city_id"] == city.id)], now).dropna(subset=["aqi"])
    if len(rated):
        mean = round(rated["aqi"].astype(float).mean())
        if mean > 200:
            out.append(("red" if mean > 300 else "amber", f"The air in {city.name} is {aqi.category(mean).lower()}: AQI {mean} over 24 hours."))
    return out


@st.fragment(run_every="60s")
def _pills(city: City) -> None:
    local = pd.Timestamp.now(ZoneInfo(city.timezone))
    everything, _ = live.snapshot()
    a = everything[(everything["city_id"] == city.id) & (everything["source"] == "metar") & (everything["metric"] == "temperature")]
    state, words = "Unavailable", "No airport report"
    if len(a):
        state = badge("metar", a.iloc[-1]["observed_at"])
        words = f"{state} data, {age_text(a.iloc[-1]['observed_at'])}"
    color = {"Live": TONES["green"], "Delayed": TONES["amber"]}.get(state, "#8a9bbd")
    st.html(f'<div class="nx-pills"><span class="nx-pill nx-when">{CALENDAR}{local:%b} {local.day}, {local.year}</span>'
            f'<span class="nx-pill nx-when">{CLOCK}{local:%I:%M %p} (IST)</span><span class="nx-pill" style="--c:{color}"><i></i>{words}</span></div>')


def topbar() -> City:
    with st.container(horizontal=True, key="topbar"):
        st.selectbox("City", [c.name for c in load_cities()], key="city", label_visibility="collapsed", width=210)
        from nexora import ui   # ui uses this file too
        city = ui.current_city()
        _pills(city)
        found = notices(city)
        with st.popover(f"Notices ({len(found)})" if found else "Notices", icon=":material/notifications:"):
            if not found:
                st.markdown(f"Nothing stands out in {city.name} right now.")
            for level, text in found:
                st.markdown(f":{'red' if level == 'red' else 'orange'}-badge[Notice] {text}")
            st.caption("From this app's own data. These are not official warnings.")
        with st.popover("Labels", icon=":material/info:"):
            st.markdown("**Observed**: measured by an instrument  \n**Model estimate**: a weather model's value for now  \n"
                        "**Forecast**: a model's value for later  \n**Simulated**: a what-if you chose, not a prediction  \n"
                        "**Live, Delayed, Stale**: how old the reading is, compared with how often its source reports")
    return city
