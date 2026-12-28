"""Road closures: shut a road and see the way round."""
import pandas as pd
import streamlit as st

from nexora import flood, maps, places, roads, typed, ui
from nexora.config import load_cities

START = {"bengaluru": ("Outer Ring Road", "Bellandur"), "chennai": ("Anna Salai", "Thousand Lights"),
         "salem": ("Junction Road", "Salem Junction"), "mumbai": ("Western Express Highway", "Andheri"),
         "delhi": ("Mathura Road", "Ashram"), "hyderabad": ("Sardar Patel Road", "Begumpet")}
USUAL, DETOUR, SHUT = "#00785f", "#f0700a", "#191919"
SIMULATED = ":orange-badge[Simulated]"
city, state = ui.current_city(), st.session_state


def set_from(text: str) -> None:
    """Reads a typed closure and fills in the boxes. Runs before the page redraws."""
    a, cities = roads.read(text), {c.id: c for c in load_cities()}
    where = a.city or ui.current_city().id
    if not a.city:   # a place that only another city has
        others = [c for c in cities if c != where and typed.known_place(a.place, maps.names(c))]
        if len(others) == 1 and not typed.known_place(a.place, maps.names(where)):
            where = others[0]
    if not a.road and not a.place:
        state["roads-said"] = "I couldn't find a road in that. Try \"close Outer Ring Road near Bellandur\"."
        return
    state["city"], state["roads-said"] = cities[where].name, ""
    for name, value in (("road", a.road), ("place", a.place), ("from", a.start), ("to", a.end)):
        state[f"roads-{name}-{where}"] = value
    state["roads-length"] = int(min(max(round((a.metres or 1000) / 250) * 250, 250), 3000))
    state["roads-all"] = a.everything


st.title(f"{city.name} road closures")
st.write("Shut a stretch of road and see the best way round. **This is a what-if on a map, not live traffic or a real closure.**")
road, near = START[city.id]
with st.form("roads-type", border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    left.text_input("Type a closure", key="roads-text", max_chars=200, placeholder=f"For example: close {road} near {near} for 2 km")
    right.form_submit_button("Run", type="primary", width="stretch",
                             on_click=lambda: state.get("roads-text", "").strip() and set_from(state["roads-text"]))
for column, text in zip(st.columns(2), (f"Close {road} near {near}", f"{near} is flooded, all roads shut for 1 km")):
    column.button(text, on_click=set_from, args=(text,), width="stretch", key=f"try-{text}")
if state.get("roads-said"):
    st.warning(state["roads-said"])

for key, value in ((f"roads-road-{city.id}", road), (f"roads-place-{city.id}", near), (f"roads-from-{city.id}", ""),
                   (f"roads-to-{city.id}", ""), ("roads-length", 1000), ("roads-all", False)):
    state.setdefault(key, value)
a, b, c = st.columns(3)
road = a.text_input("Road", key=f"roads-road-{city.id}", max_chars=80, help="Leave it empty to use the main road nearest the place.")
near = b.text_input("Near", key=f"roads-place-{city.id}", max_chars=100)
length = c.slider("Length shut", 250, 3000, step=250, format="%d m", key="roads-length")
everything = st.toggle("Shut every road in that area, as a flood might", key="roads-all")
with st.expander("Check your own trip (optional)", expanded=bool(state[f"roads-from-{city.id}"])):
    a, b = st.columns(2)
    origin = a.text_input("From", key=f"roads-from-{city.id}", max_chars=100)
    target = b.text_input("To", key=f"roads-to-{city.id}", max_chars=100)


def find(text: str):
    """A place, or None after saying what went wrong."""
    found, failed = places.search(text, city)
    if not found:
        st.warning("The place search did not answer. Try again in two minutes, or type coordinates." if failed else
                   f"Nothing called \"{text}\" was found near {city.name}.")
        return None
    return found[0]


with st.spinner("Finding the place"):
    spot = find(near) if near.strip() else None
if near.strip() and spot is None:
    st.stop()
centre = (spot.latitude, spot.longitude) if spot else (city.latitude, city.longitude)
net = roads.network(city.id)
ids = roads.find_road(city.id, road, *centre) if road.strip() else []
by_place = near.strip() or f"the centre of {city.name}"
if not ids:
    nearest = roads.main_road_near(city.id, *centre)
    if nearest is None:
        st.warning(f"There is no main road within 3 km of {by_place} on the map.")
        st.stop()
    if road.strip():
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


def km(metres: float) -> str:
    return f"{metres / 1000:.1f} km"


def minutes(seconds: float) -> str:
    return f"{seconds / 60:.0f} min"


def table(route: roads.Route) -> pd.DataFrame:
    return pd.DataFrame([{"Follow": n, "For": km(m) if m >= 1000 else f"{round(m, -1):.0f} m"} for n, m in roads.steps(route)])


def compare(title: str, before: roads.Route, after: roads.Route | None, key: str) -> None:
    """One journey: cards, map and the roads to follow."""
    st.markdown(f"**{title}** {SIMULATED}")
    more = after.seconds - before.seconds if after else 0
    values = (("Usual way", minutes(before.seconds), km(before.metres)),
              ("Way round", minutes(after.seconds) if after else "None", km(after.metres) if after else "No other road joins these ends"),
              ("Extra time", f"{more / 60:+.1f} min" if after else "Cut off",
               f"{(after.metres - before.metres) / 1000:+.1f} km, without queues" if after else ""))
    for column, (name, value, note) in zip(st.columns(3), values):
        with column.container(border=True, height="stretch"):
            st.metric(name, value)
            st.caption(note)
    lines = [{"path": before.path, "color": USUAL, "width": 11}]
    cars = [{"path": before.path, "color": USUAL, "name": "Usual way", "seconds": before.seconds}]
    if after:
        lines.append({"path": after.path, "color": DETOUR, "width": 5})
        cars.append({"path": after.path, "color": DETOUR, "name": "Way round", "seconds": after.seconds})
    lines += [{"path": s, "color": SHUT, "width": 7, "dash": True} for s in shut.shapes[:400]]
    note = f"Usual way {minutes(before.seconds)}. " + (f"Way round {minutes(after.seconds)}." if after else "No way round.")
    maps.show(city, lines=lines, cars=cars, note=note, key=f"roads-{key}", height=620,
              legend=[(USUAL, "Usual way"), (DETOUR, "Way round"), (SHUT, "Shut")])
    a, b = st.columns(2)
    a.markdown("**Way round, road by road**")
    if after:
        a.dataframe(table(after), hide_index=True, width="stretch")
    b.markdown("**Usual way**")
    b.dataframe(table(before), hide_index=True, width="stretch")


if origin.strip() and target.strip():
    start, end = find(origin), find(target)
    if start and end:
        before, after = roads.trip(city.id, shut, (start.latitude, start.longitude), (end.latitude, end.longitude))
        if before is None:
            st.warning("Those two places are too close together, or not joined by road on this map.")
        elif not set(before.edges.tolist()) & set(shut.closed.tolist()):
            st.success(f"Your trip from {start.name} to {end.name} does not use the shut road: {km(before.metres)}, {minutes(before.seconds)}.")
        else:
            compare(f"Your trip, {start.name} to {end.name}", before, after, "trip")
            st.divider()

if shut.tested:
    hit = len(shut.lost) + shut.cut
    a, b, c = st.columns(3)
    for column, name, value, note in (
            (a, "Journeys affected", f"{hit} of {shut.tested}", "Journeys between main roads about 2 km or more out"),
            (b, "Extra time for them, average", f"{sum(shut.lost) / len(shut.lost) / 60:.1f} min" if shut.lost else "None", "At normal speeds, without queues"),
            (c, "Extra time, worst", f"{max(shut.lost) / 60:.1f} min" if shut.lost else "None",
             f"{shut.cut} more have no way round" if shut.cut else "Every journey still has a way")):
        with column.container(border=True, height="stretch"):
            st.metric(name, value)
            st.markdown(SIMULATED)
            st.caption(note)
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
with st.expander("Method and limits"):
    st.markdown("\n".join(f"- {x}" for x in [
        "**Roads** come from OpenStreetMap, from motorways down to residential streets. Missing or outdated roads and one-way signs are possible.",
        "**Times are estimates, not live traffic.** Each kind of road has one assumed speed: "
        + ", ".join(f"{k.replace('_', ' ')} {v * 3.6:.0f}" for k, v in zip(roads.KINDS, roads.SPEED)) + " km/h, plus 4 seconds a junction.",
        "**Real delays would be longer,** because everyone moves to the same few roads and queues form. This does not model queues, signals or how wide a road is.",
        "**Turn bans are not included,** and neither are temporary restrictions. The way round may use narrow streets.",
        "**Which journeys:** up to 14 main roads into and 14 out of a circle around the closure are paired up, and each pair is routed with the "
        "road open and shut. The maps show one affected journey each way, not the only detour.",
        "**Do not use this for driving or emergencies.** Follow the traffic police and road signs."]))
