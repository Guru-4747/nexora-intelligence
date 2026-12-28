"""Routes and closures: the way between two places, and the way round a shut road."""
import pandas as pd
import streamlit as st

from datetime import datetime, timezone

from nexora import flood, look, maps, places, roads, traffic, typed, ui
from nexora.config import load_cities

START = {"bengaluru": ("Outer Ring Road", "Bellandur"), "chennai": ("Anna Salai", "Thousand Lights"),
         "salem": ("Junction Road", "Salem Junction"), "mumbai": ("Western Express Highway", "Andheri"),
         "delhi": ("Mathura Road", "Ashram"), "hyderabad": ("Sardar Patel Road", "Begumpet")}
USUAL, DETOUR, SHUT = "#22d3ee", "#ff8a1f", "#ff3b3b"
SIMULATED = ":orange-badge[Simulated]"
ROUTE, CLOSE, SPEEDS = "A route", "A closed road", "Live speeds"
TRIP = {"bengaluru": ("Koramangala", "Whitefield"), "chennai": ("T Nagar", "Velachery"), "salem": ("Salem Junction", "Ammapet"),
        "mumbai": ("Bandra", "Worli"), "delhi": ("Connaught Place", "Hauz Khas"), "hyderabad": ("Hitec City", "Begumpet")}
OTHER = "#b69bff"
CARD = {"Quickest way": ("cyan", "route", "road"), "Another way": ("violet", "alt_route", "road"), "Flood-prone areas on the way": ("amber", "flood", "water"),
        "Usual way": ("cyan", "route", "road"), "Way round": ("amber", "alt_route", "road"), "Extra time": ("red", "more_time", "road"),
        "Journeys affected": ("amber", "warning", "road"), "Extra time for them, average": ("red", "more_time", "road"), "Extra time, worst": ("red", "timer", "road"),
        "Speed compared with empty roads": ("cyan", "speed", "road"), "Slowest road": ("red", "warning", "road"), "Roads below half speed": ("amber", "traffic", "road")}
city, state = ui.current_city(), st.session_state


def set_from(text: str) -> None:
    """Reads a typed route or closure and fills in the boxes. Runs before the page redraws."""
    a, cities = roads.read(text), {c.id: c for c in load_cities()}
    where, asked = a.city or ui.current_city().id, a.place or a.start
    if not a.city and asked.lower() not in {k.lower() for k in places.known(where)}:   # a place that only another city has
        others = [c for c in cities if c != where and asked.lower() in {k.lower() for k in places.known(c)}]
        where = others[0] if len(others) == 1 else where
    if not (a.road or a.place or (a.start and a.end)):
        state["roads-said"] = "I couldn't find a route or a road in that. Try \"from Koramangala to Whitefield\" or \"close Outer Ring Road near Bellandur\"."
        return
    state["city"], state["roads-said"] = cities[where].name, ""
    state["roads-mode"] = CLOSE if a.road or a.place else ROUTE
    names = {k.lower(): k for k in places.known(where)}
    for name, value in (("from", a.start), ("to", a.end), *((("road", a.road), ("place", a.place)) if a.road or a.place else ())):
        if value or state["roads-mode"] == CLOSE:
            state[f"roads-{name}-{where}"] = names.get(value.lower(), value) if name != "road" else value
    if state["roads-mode"] == CLOSE:
        state["roads-length"] = int(min(max(round((a.metres or 1000) / 250) * 250, 250), 3000))
        state["roads-all"] = a.everything


def swap() -> None:
    a, b = f"roads-from-{city.id}", f"roads-to-{city.id}"
    state[a], state[b] = state.get(b), state.get(a)


st.title(f"{city.name} routes and closures")
st.write("See the way between two places, or shut a road and see the way round. "
         "**Times are estimates at normal speeds, not live traffic.**")
road, near = START[city.id]
first, last = TRIP[city.id]
hero = st.container(border=True, key="hero-roads")
with hero.form("roads-type", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    left.text_input("Type what you want", key="roads-text", max_chars=200, placeholder=f"For example: from {first} to {last}")
    right.form_submit_button("Run", type="primary", width="stretch",
                             on_click=lambda: state.get("roads-text", "").strip() and set_from(state["roads-text"]))
for column, text in zip(hero.columns(3), (f"From {first} to {last}", f"Close {road} near {near}", f"{near} is flooded, all roads shut for 1 km")):
    column.button(text, on_click=set_from, args=(text,), width="stretch", key=f"try-{text}")
if state.get("roads-said"):
    st.warning(state["roads-said"])

for key, value in ((f"roads-road-{city.id}", road), (f"roads-place-{city.id}", near), (f"roads-from-{city.id}", first),
                   (f"roads-to-{city.id}", last), ("roads-length", 1000), ("roads-all", False), ("roads-mode", ROUTE)):
    state.setdefault(key, value)
mode = st.radio("Show", (ROUTE, CLOSE, *((SPEEDS,) if traffic.key() else ())), horizontal=True, key="roads-mode")


def live_speeds() -> None:
    """TomTom speeds for ten roads. Nothing is kept: the next press asks again."""
    st.write("Speed right now against the speed on an empty road, at one point on each of ten major roads.")
    pressed = st.button("Get speeds now", type="primary", key="roads-speeds")
    st.caption(f"This uses about 10 of TomTom's 20,000 free requests a month. Used from this computer this month: {traffic.used():,}.")
    if not pressed:
        return
    try:
        with st.spinner("Asking TomTom"):
            found, credit = traffic.speeds(city), traffic.credit()
    except traffic.TrafficError as e:
        st.error(str(e))
        return
    if not found:
        st.info("TomTom has no speeds for these roads right now.")
        return
    asked, slow = ui.clock(pd.Timestamp(datetime.now(timezone.utc)), city), sorted(found, key=lambda s: s.share)
    a, b, c = st.columns(3)
    for column, name, value, note in (
            (a, "Speed compared with empty roads", f"{sum(s.share for s in found) / len(found):.0%}", f"{len(found)} roads, asked at {asked}"),
            (b, "Slowest road", "Closed" if slow[0].closed else f"{slow[0].now:.0f} km/h", f"{slow[0].road}, {slow[0].usual:.0f} km/h when empty" if not slow[0].closed else f"{slow[0].road} is closed"),
            (c, "Roads below half speed", f"{sum(s.share < 0.5 for s in found)} of {len(found)}", "Counting closed ones")):
        look.tile(column, name, value, *CARD[name], ":blue-badge[Observed]", note)
    maps.show(city, key="speeds", height=640, points=[
        maps.point(s.lat, s.lon, s.road, "TomTom live speed",
                   [f"Now: {s.now:.0f} km/h", f"Empty road: {s.usual:.0f} km/h", traffic.level(s)[0]],
                   dict(zip(("text", "color", "ink"), ("✕" if s.closed else f"{s.now:.0f}", *traffic.level(s)[1:])))) for s in found],
        lines=[{"path": s.path, "color": traffic.level(s)[1], "width": 7} for s in found if len(s.path) > 1],
        legend=[("#009a50", "80% of empty road or more"), ("#ff9900", "50 to 79%"), ("#b3261e", "Below 50%"), ("#191919", "Closed")])
    st.dataframe(pd.DataFrame([{"Road": s.road, "Now": f"{s.now:.0f} km/h", "Empty road": f"{s.usual:.0f} km/h", "Of empty road": round(s.share * 100),
                                "Traffic": traffic.level(s)[0], "Confidence": round(s.confidence * 100)} for s in slow]),
                 hide_index=True, width="stretch", column_config={"Of empty road": st.column_config.NumberColumn(format="%d%%"),
                                                                  "Confidence": st.column_config.NumberColumn(format="%d%%")})
    st.caption(f"{credit}. Traffic data from TomTom, asked at {asked}. One point stands for each road, so other parts can differ. "
               "This is not a prediction, and the routes on this page do not use it. " + maps.HELP)


if mode == SPEEDS:
    live_speeds()
    st.stop()
known = places.known(city.id)
if mode == CLOSE:
    a, b, c = st.columns(3)
    road = ui.suggest(a, "Road", roads.longest(city.id), f"roads-road-{city.id}", road, help="Leave it empty to use the main road nearest the place.")
    near = ui.suggest(b, "Near", known, f"roads-place-{city.id}", near)
    length = c.slider("Length shut", 250, 3000, step=250, format="%d m", key="roads-length")
    everything = st.toggle("Shut every road in that area, as a flood might", key="roads-all")
a, b, c = st.columns([5, 5, 1], vertical_alignment="bottom")
origin = ui.suggest(a, "From" if mode == ROUTE else "Your trip from (optional)", known, f"roads-from-{city.id}", first)
target = ui.suggest(b, "To" if mode == ROUTE else "To (optional)", known, f"roads-to-{city.id}", last)
c.button("⇄", on_click=swap, help="Swap From and To", width="stretch", key="roads-swap")


def find(text: str):
    """A place, or None after saying what went wrong."""
    found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes, or type coordinates." if failed else
                   f"Nothing called \"{text}\" was found near {city.name}.")
        return None
    return found[0]


def km(metres: float) -> str:
    return f"{metres / 1000:.1f} km"


def minutes(seconds: float) -> str:
    return f"{seconds / 60:.0f} min"


def table(route: roads.Route) -> pd.DataFrame:
    return pd.DataFrame([{"Follow": n, "For": km(m) if m >= 1000 else f"{round(m, -1):.0f} m"} for n, m in roads.steps(route)])


def passes(route: roads.Route) -> tuple[list[str], int, int]:
    """Neighbourhoods along a route in order, and how many of its flood-map areas score over 80."""
    cells, step = [], max(len(route.path) // 150, 1)
    for lat, lon in route.path[::step]:
        row = flood.at(city.id, float(lat), float(lon))
        if row is not None and (not cells or cells[-1].cell != row.cell):
            cells.append(row)
    names = list(dict.fromkeys(maps.area_name(city.id, r.cell).removeprefix("Near ") for r in cells))
    return names, sum(r.score > 80 for r in {r.cell: r for r in cells}.values()), len({r.cell for r in cells})


def show_route(start, end) -> None:
    ends = [(p.latitude, p.longitude) for p in (start, end)]
    net = roads.network(city.id)
    for p, at in zip((start, end), ends):
        gap = roads.distance(net.node[net.nearest_node(*at)], at)
        if gap > 1500:
            st.warning(f"{p.name} is {gap / 1000:.1f} km from the nearest road on this map, so the route starts or ends short of it.")
    best, _ = roads.trip(city.id, None, *ends)
    if best is None:
        st.warning("Those two places are at the same spot on the road map. Pick places further apart.")
        return
    other = roads.another(city.id, best, *ends)
    st.subheader(f"{start.name} to {end.name}")
    names, wet, areas = passes(best)
    key = "route"
    for column, (name, value, note) in zip(st.columns(3), (
            ("Quickest way", minutes(best.seconds), f"{km(best.metres)}, at normal speeds"),
            ("Another way", minutes(other.seconds) if other else "None close", f"{km(other.metres)}, mostly on other roads" if other else "Every other way is much longer"),
            ("Flood-prone areas on the way", f"{wet} of {areas}", "Areas in the highest fifth of the flood map"
             + ("" if flood.checked(city.id) else ", which is experimental here")))):
        look.tile(column, name, value, *CARD[name], note=note, key=key)
    lines = [{"path": best.path, "color": USUAL, "width": 7}]
    cars = [{"path": best.path, "color": USUAL, "name": "Quickest way", "seconds": best.seconds}]
    if other:
        lines.insert(0, {"path": other.path, "color": OTHER, "width": 5})
        cars.append({"path": other.path, "color": OTHER, "name": "Another way", "seconds": other.seconds})
    wide, side = st.columns([3, 1.15])
    with look.panel(f"{start.name} to {end.name}", "map", "Times at normal speeds, not live traffic", key="route-map", where=wide):
        maps.show(city, lines=lines, cars=cars, ends=(start, end), key=f"route-{start.name}-{end.name}", height=640,
                  note=f"Quickest {minutes(best.seconds)}, {km(best.metres)}." + (f" Another way {minutes(other.seconds)}, {km(other.metres)}." if other else ""),
                  legend=[(USUAL, "Quickest way"), *([(OTHER, "Another way")] if other else [])])
    with look.panel("Quickest way, road by road", "turn_right", where=side):
        guide(best, USUAL)
    if other:
        with look.panel("Another way", "alt_route", key="another", where=side):
            guide(other, OTHER, 6)
    if names:
        st.markdown("**Passes through:** " + ", ".join(names[:25]) + (" and more" if len(names) > 25 else ""))
    st.caption(maps.HELP)


def guide(route: roads.Route, color: str, most: int = 9) -> None:
    """The roads to follow, with a bar for how much of the way each one is."""
    found = roads.steps(route)
    look.rows([{"name": n, "value": km(m) if m >= 1000 else f"{round(m, -1):.0f} m", "bar": m / route.metres * 100, "color": color} for n, m in found[:most]])
    if len(found) > most:
        with st.expander(f"All {len(found)} steps"):
            st.dataframe(table(route), hide_index=True, width="stretch")


def limits() -> None:
    with st.expander("Method and limits"):
        st.markdown("\n".join(f"- {x}" for x in LIMITS))


LIMITS = [
    "**Roads** come from OpenStreetMap, from motorways down to residential streets. Missing or outdated roads and one-way signs are possible.",
    "**Times are estimates, not live traffic.** Each kind of road has one assumed speed: "
    + ", ".join(f"{k.replace('_', ' ')} {v * 3.6:.0f}" for k, v in zip(roads.KINDS, roads.SPEED)) + " km/h, plus 4 seconds a junction.",
    "**Real delays would be longer,** because everyone moves to the same few roads and queues form. This does not model queues, signals or how wide a road is.",
    "**Turn bans are not included,** and neither are temporary restrictions. The way round may use narrow streets.",
    "**Which journeys a closure affects:** up to 14 main roads into and 14 out of a circle around the closure are paired up, and each pair is routed with the "
    "road open and shut. The maps show one affected journey each way, not the only detour.",
    "**Do not use this for driving or emergencies.** Follow the traffic police and road signs."]
if mode == ROUTE:
    if not (origin and target):
        st.info("Pick where you start and where you are going, and the route appears here.")
    else:
        start, end = find(origin), find(target)
        if start and end:
            with st.spinner("Finding the way"):
                show_route(start, end)
    limits()
    st.stop()

with st.spinner("Finding the place"):
    spot = find(near) if near else None
if near and spot is None:
    st.stop()
centre = (spot.latitude, spot.longitude) if spot else (city.latitude, city.longitude)
net = roads.network(city.id)
ids = roads.find_road(city.id, road, *centre) if road else []
by_place = near or f"the centre of {city.name}"
if not ids:
    nearest = roads.main_road_near(city.id, *centre)
    if nearest is None:
        st.warning(f"There is no main road within 3 km of {by_place} on the map.")
        st.stop()
    if road:
        st.warning(f"No road called \"{road}\" was found near {by_place}, so this uses the nearest main road, "
                   f"**{net.names[nearest]}**. OpenStreetMap may know the road by another name.")
    ids = [nearest]
with st.spinner("Comparing journeys"):
    shut = roads.close(city.id, ids, *centre, length, everything)
middle = net.middle[shut.closed].mean(axis=0)
apart = roads.distance(middle, centre)
if apart > 2500:
    st.info(f"The nearest part of {shut.road} is {apart / 1000:.1f} km from {by_place}.")

what = f"Every road within {length / 2:.0f} m of {shut.road} near {by_place}" if everything else \
    f"About {length:,} m of {shut.road} near {by_place}"
st.subheader(f"{what} is shut")


def compare(title: str, before: roads.Route, after: roads.Route | None, key: str, ends=()) -> None:
    """One journey: cards, map and the roads to follow."""
    st.markdown(f"**{title}** {SIMULATED}")
    more = after.seconds - before.seconds if after else 0
    values = (("Usual way", minutes(before.seconds), km(before.metres)),
              ("Way round", minutes(after.seconds) if after else "None", km(after.metres) if after else "No other road joins these ends"),
              ("Extra time", f"{more / 60:+.1f} min" if after else "Cut off",
               f"{(after.metres - before.metres) / 1000:+.1f} km, without queues" if after else ""))
    for column, (name, value, note) in zip(st.columns(3), values):
        look.tile(column, name, value, *CARD[name], note=note, key=key)
    lines = [{"path": before.path, "color": USUAL, "width": 11}]
    cars = [{"path": before.path, "color": USUAL, "name": "Usual way", "seconds": before.seconds}]
    if after:
        lines.append({"path": after.path, "color": DETOUR, "width": 5})
        cars.append({"path": after.path, "color": DETOUR, "name": "Way round", "seconds": after.seconds})
    lines += [{"path": s, "color": SHUT, "width": 7, "dash": True} for s in shut.shapes[:400]]
    note = f"Usual way {minutes(before.seconds)}. " + (f"Way round {minutes(after.seconds)}." if after else "No way round.")
    wide, side = st.columns([3, 1.15])
    with look.panel("The usual way and the way round", "map", key=f"closure-map-{key}", where=wide):
        maps.show(city, lines=lines, cars=cars, note=note, ends=ends, key=f"roads-{key}", height=600,
                  legend=[(USUAL, "Usual way"), (DETOUR, "Way round"), (SHUT, "Shut")])
    if after:
        with look.panel("Way round, road by road", "alt_route", key=f"round-{key}", where=side):
            guide(after, DETOUR)
    with look.panel("Usual way", "route", key=f"usual-{key}", where=side):
        guide(before, USUAL, 6)


if origin and target:
    start, end = find(origin), find(target)
    if start and end:
        before, after = roads.trip(city.id, shut, (start.latitude, start.longitude), (end.latitude, end.longitude))
        if before is None:
            st.warning("Those two places are too close together, or not joined by road on this map.")
        elif not set(before.edges.tolist()) & set(shut.closed.tolist()):
            st.success(f"Your trip from {start.name} to {end.name} does not use the shut road.")
            show_route(start, end)
            st.divider()
        else:
            compare(f"Your trip, {start.name} to {end.name}", before, after, "trip", (start, end))
            st.divider()

if shut.tested:
    hit = len(shut.lost) + shut.cut
    a, b, c = st.columns(3)
    for column, name, value, note in (
            (a, "Journeys affected", f"{hit} of {shut.tested}", "Journeys between main roads about 2 km or more out"),
            (b, "Extra time for them, average", f"{sum(shut.lost) / len(shut.lost) / 60:.1f} min" if shut.lost else "None", "At normal speeds, without queues"),
            (c, "Extra time, worst", f"{max(shut.lost) / 60:.1f} min" if shut.lost else "None",
             f"{shut.cut} more have no way round" if shut.cut else "Every journey still has a way")):
        look.tile(column, name, value, *CARD[name], SIMULATED, note)
if shut.problem:
    st.info(shut.problem)
    maps.show(city, lines=[{"path": s, "color": SHUT, "width": 7, "dash": True} for s in shut.shapes[:400]], key="roads-only",
              legend=[(SHUT, "Shut")])
for i, w in enumerate(shut.ways):
    others = [x.heading for x in shut.ways if x is not w]
    compare(w.heading if w.heading not in others else f"{w.heading}, journey {i + 1}", w.before, w.after, str(i))

row = flood.at(city.id, float(middle[0]), float(middle[1]))
if row is not None:
    st.caption(f"Flood score where the road is shut: {row.score} of 100 ({flood.band(row.score).lower()})"
               + ("." if flood.checked(city.id) else ", from an experimental map."))
st.caption(maps.HELP)
limits()
