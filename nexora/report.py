"""The city report: one PDF with what the app knows right now. Uses the same lookups as the assistant."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from nexora import flood, library, maps, places, tools
from nexora.config import City
from nexora.ml import predict, predict_air

INK, SOFT, LINE, GREEN = (25, 25, 25), (95, 95, 95), (215, 215, 215), (0, 120, 95)
KEEP = 5   # flood areas listed
DISCLAIMER = ("NEXORA INTELLIGENCE is an educational prototype. Nothing here is an official warning or an emergency instruction. "
              "In an emergency in India, call 112.")
SOURCES = ["Aviation Weather Center (NOAA): airport reports", "Open-Meteo.com (CC BY 4.0): forecasts and values at a place",
           "OpenAQ and its data providers: air-quality stations", "OpenStreetMap contributors: places, drains and roads",
           "Copernicus DEM (European Union, ESA): land heights in the flood map"]


def _plain(text: str) -> str:
    """The PDF's built-in font covers Western European letters only."""
    text = re.sub(r"\*\*", "", text).translate(str.maketrans({"–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "..."}))
    return text.encode("latin-1", "replace").decode("latin-1")


class Paper(FPDF):
    title_line = ""

    def __init__(self):
        super().__init__()
        self.kept: list[tools.Fact] = []   # every fact printed, for the CSV

    def footer(self):
        self.set_y(-13)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*SOFT)
        self.cell(0, 5, _plain(f"{self.title_line}. Page {self.page_no()} of {{nb}}"), align="C")

    def heading(self, text: str, room: float = 34):
        if self.will_page_break(room):
            self.add_page()
        self.ln(4)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*INK)
        self.cell(0, 8, _plain(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def words(self, text: str, size: float = 10, color=INK, style: str = ""):
        self.set_font("Helvetica", style, size)
        self.set_text_color(*color)
        self.multi_cell(0, size * 0.5, _plain(text), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def facts(self, facts: list[tools.Fact]):
        """A table of what, value, kind and source."""
        self.kept += facts
        self.set_font("Helvetica", size=9)
        self.set_text_color(*INK)
        self.set_draw_color(*LINE)
        self.set_fill_color(255, 255, 255)   # the map leaves its last colour behind
        self.set_line_width(0.2)
        with self.table(col_widths=(66, 34, 26, 64), line_height=4.6, padding=1.2, borders_layout="HORIZONTAL_LINES", text_align="LEFT") as t:
            for row in (("What", "Value", "Type", "Source and time"), *((f.name, f.value, f.kind, f"{f.source}{', ' + f.when if f.when else ''}") for f in facts)):
                line = t.row()
                for x in row:
                    line.cell(_plain(x[:1].upper() + x[1:]))
        self.ln(1.5)


def _map(pdf: Paper, city: City, top: pd.DataFrame, place) -> None:
    """The flood map drawn as shapes, with the listed areas numbered."""
    fs = flood.shapes(city.id)["features"]
    pts = [p for f in fs for p in f["geometry"]["coordinates"][0]]
    west, east = min(p[0] for p in pts), max(p[0] for p in pts)
    south, north = min(p[1] for p in pts), max(p[1] for p in pts)
    squeeze = 0.0175 * (south + north) / 2   # radians, for the width of a degree at this latitude
    wide = (east - west) * (1 - squeeze**2 / 2)
    scale = min(120 / wide, 105 / (north - south))
    if pdf.will_page_break((north - south) * scale + 12):
        pdf.add_page()
    x0, y0 = pdf.l_margin + (pdf.epw - wide * scale) / 2, pdf.get_y() + 2

    def at(lon, lat):
        return x0 + (lon - west) / (east - west) * wide * scale, y0 + (north - lat) * scale
    for f in fs:
        color = maps.PAPER[min(int(f["properties"]["score"] / 100 * len(maps.PAPER)), len(maps.PAPER) - 1)].lstrip("#")
        rgb = tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
        pdf.set_fill_color(*rgb)
        pdf.set_draw_color(*rgb)
        pdf.set_line_width(0.05)
        pdf.polygon([at(*p) for p in f["geometry"]["coordinates"][0][:-1]], style="DF")
    pdf.set_font("Helvetica", "B", 8)
    marks = [(r.lon, r.lat, str(i), (179, 38, 30)) for i, r in enumerate(top.itertuples(), 1)]
    if place:
        marks.append((place.longitude, place.latitude, "*", GREEN))
    for lon, lat, text, color in marks:
        x, y = at(lon, lat)
        pdf.set_fill_color(*color)
        pdf.set_draw_color(255, 255, 255)
        pdf.set_line_width(0.3)
        pdf.circle(x=x, y=y, radius=2.5, style="DF")
        pdf.set_text_color(255, 255, 255)
        pdf.set_xy(x - 3, y - 2)
        pdf.cell(6, 4, text, align="C")
    pdf.set_xy(pdf.l_margin, y0 + (north - south) * scale + 2)


def _advice(city: City, topics: list[str]) -> list[library.Passage]:
    words = {"flood": "flood water keep out power drains kit", "air": "pollution mask exercise older children traffic", "heat": "heat water sun noon older vehicle"}
    return [p for t in topics for p in library.search(words[t], t, city.id, 4)]


SECTIONS = {"now": "Conditions now", "next": "Next 24 hours", "flood": "Flood map and ranking", "advice": "Official advice",
            "phones": "Helplines", "models": "Model test results"}   # the sources are always printed


def build(city: City, place: places.Place | None = None, sections=tuple(SECTIONS)) -> bytes:
    return make(city, place, sections)[0]


def make(city: City, place: places.Place | None = None, sections=tuple(SECTIONS)) -> tuple[bytes, list[tools.Fact]]:
    """The PDF, and the facts printed in it."""
    made = datetime.now(timezone.utc).astimezone(ZoneInfo(city.timezone))
    where = f"{place.name}, {city.name}" if place else city.name
    pdf = Paper()
    pdf.title_line = f"NEXORA INTELLIGENCE report for {where}, {made.day} {made:%B %Y, %H:%M}"
    pdf.set_title(_plain(pdf.title_line))
    pdf.set_margins(15, 15)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.words("NEXORA INTELLIGENCE", 9, GREEN, "B")
    pdf.words(f"{where}: city report", 20, INK, "B")
    pdf.words(f"Made on {made:%A}, {made.day} {made:%B %Y at %H:%M} local time. {DISCLAIMER}", 9, SOFT)

    ahead, limits, tips = tools.weather_ahead(city, "hours", 24, place), [], []
    for key, title, parts, empty in (("now", "Now", lambda: (tools.current_weather(city, place), tools.current_air(city, place)), "No source has a recent reading."),
                                     ("next", "Next 24 hours", lambda: (ahead, tools.air_ahead(city, place)), "No forecast is available right now.")):
        if key not in sections:
            continue
        parts = parts()
        pdf.heading(title)
        facts = [f for p in parts for f in p.facts]
        if facts:
            pdf.facts(facts)
        else:
            pdf.words(empty)
        limits += [x for p in parts for x in p.limits]
    for x in dict.fromkeys(limits):
        pdf.words(x, 8.5, SOFT)

    if "flood" in sections:
        pdf.heading("Where water could collect", 60)
        pdf.words("Areas ranked by the land alone: how low they are, how near a drain, and how much land drains through. It is not a flood forecast.")
        top = maps.top_areas(city.id, KEEP)
        if place:
            spot = tools.flood_place(city, place)
            pdf.words((f"{place.name} scores {spot.v['score_text']}, {spot.v['band']} for {city.name}." if "score" in spot.v else spot.limits[0]), style="B")
        _map(pdf, city, top, place)
        pdf.words("Darker is a higher score. The numbers are the areas below." + (f" The star is {place.name}." if place else ""), 8.5, SOFT)
        pdf.ln(1)
        for i, r in enumerate(top.itertuples(), 1):
            why = "; ".join(flood.reasons(r))
            pdf.words(f"{i}. {r.name}: {r.score} out of 100." + (f" {why[0].upper()}{why[1:]}." if why else ""), 9.5)
        pdf.words(" ".join([flood.trust(city.id), *flood.gaps(city.id)]), 8.5, SOFT)

    if "advice" in sections:
        pdf.heading("What people can do", 50)
        tips = _advice(city, ["flood", "air", "heat"] if ahead.v.get("max", 0) >= 32 else ["flood", "air"])
        for p in tips:
            pdf.words(f"- {p.say}", 9.5)
        pdf.words("From published official advice, in our own words.", 8.5, SOFT)

    if "phones" in sections:
        pdf.heading("Who to call")
        for h in library.helplines(city.id):
            pdf.words(f"{h['number']}: {h['name']}", 9.5)
        pdf.words(f"Checked on {library.checked()}. Numbers can change. If one fails, call 112.", 8.5, SOFT)

    if "models" in sections:
        pdf.heading("Models used", 45)
        pdf.facts(tools.accuracy(city).facts)
        meta, pm = predict.info(), predict_air.info(city.id)
        pdf.words(f"Temperature and rain models {meta['version']}, tested up to {meta['test_until']}." +
                  (f" PM2.5 model {pm['version']}, tested from {pm['test_from']} to {pm['test_until']}." if pm else f" {city.name} has no PM2.5 model."), 8.5, SOFT)

    pdf.heading("Sources", 50)
    for name in [*SOURCES, *dict.fromkeys(p.source for p in tips), *(dict.fromkeys(h["source"] for h in library.helplines(city.id) if "source" in h) if "phones" in sections else [])]:
        pdf.words(f"- {name}", 8.5)
    pdf.words("Live app: nexora-intelligence-yxkxcgwmnxc2ru2aervwzv.streamlit.app", 8.5, SOFT)
    return bytes(pdf.output()), pdf.kept


def pictures(pdf: bytes, width: int = 900) -> list:
    """Each page as an image, for the preview."""
    import pypdfium2
    doc = pypdfium2.PdfDocument(pdf)
    try:
        return [page.render(scale=width / page.get_width()).to_pil() for page in doc]
    finally:
        doc.close()
