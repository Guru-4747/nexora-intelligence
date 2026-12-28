"""Ask NEXORA: questions in plain words, answered from the app's own data."""
import pandas as pd
import streamlit as st

from nexora import assistant, flood, gemini, look, maps, places, tools, ui
from nexora.ask import MOST, Scenario
from nexora.scenario import settings

TAG = {"Observed": "blue", "Model estimate": "violet", "Forecast": "violet", "Simulated": "orange", "Map score": "gray", "Model test": "gray", "Official": "green"}
KEEP, A_VISIT = 12, 5   # exchanges kept on the page, and questions one visitor may send to Gemini
UNITS = {"percent": "%d%%", "extra_mm": "%d mm", "degrees": "%.1f °C", "wind_percent": "%d%%", "rain_mm": "%d mm"}
LABELS = {"percent": {"rain": "Change the forecast rain by", "pollution": "Change PM2.5 by"}, "extra_mm": "Extra rain", "hours": "Over the next (hours)",
          "degrees": "Hotter by", "days": "For the next (days)", "wind_percent": "Change the wind by", "rain_mm": "Extra rain each day"}
city, state = ui.current_city(), st.session_state
state.setdefault("ask-log", [])


def send(text: str) -> None:
    if text and text.strip():
        state["ask-new"] = text.strip()[:MOST]


def steps(a: assistant.Answer) -> list[str]:
    """What was really done for this answer: where it looked, then the check on its numbers."""
    names = {"OpenAQ": "Air stations", "Open-Meteo": "Weather model", "NEXORA flood map": "Flood map", "OpenStreetMap": "Road map", "Copernicus": "Land heights",
             "NEXORA": "Our models", "irport": "Airport report"}
    used = [next((v for k, v in names.items() if k in f.source), f.source) for f in a.facts]
    read = "Gemini read the question" if a.question.read_by == "gemini" else "Question read"
    return [read, *dict.fromkeys(used), *(["Official advice"] if a.question.kind in ("advice", "emergency") else []), *(["Numbers checked"] if a.facts and not a.held else [])]


def show(a: assistant.Answer, n: int, newest: bool) -> None:
    if a.facts or a.question.kind == "advice":
        look.chips(steps(a))
    st.markdown(f"#### {a.title}")
    if a.lines:
        st.markdown("\n\n".join(a.lines) if len(a.lines) < 4 else "\n".join(f"- {x}" for x in a.lines))
    if a.question.read_by == "gemini":
        st.caption("Gemini helped read this question. The answer is from this app's data.")
    if newest and a.question.kind == "scenario" and a.question.what_if:
        edit(a, n)
    if a.limits:
        st.caption("  \n".join(a.limits))
    if a.facts:
        with st.expander("Where this comes from", expanded=a.held):
            st.dataframe(pd.DataFrame([{"What": f.name, "Value": f.value, "Type": f.kind, "Source": f.source, "Time": f.when} for f in a.facts]),
                         hide_index=True, width="stretch")
    if a.links:
        st.caption("Sources: " + ", ".join(f"[{name}]({url})" for name, url in a.links))
    if a.page:
        path, name = assistant.PAGES[a.page]
        st.page_link(path, label=f"Open {name}", icon=":material/arrow_forward:")


def edit(a: assistant.Answer, n: int) -> None:
    """The fields understood, open to change. Changing one runs it again."""
    q, sliders = a.question, settings()[a.question.what_if.kind]["sliders"]
    with st.container(border=True):
        st.markdown(":orange-badge[Simulated] **What I understood.** Change anything to run it again.")
        new = {}
        for column, (name, s) in zip(st.columns(len(sliders)), sliders.items()):
            label, value, key = LABELS[name], q.what_if.values[name], f"ask-{n}-{name}"
            label = label[q.what_if.kind] if isinstance(label, dict) else label
            if isinstance(s, dict):
                new[name] = column.slider(label, s["min"], s["max"], type(s["step"])(value), s["step"], format=UNITS[name], key=key)
            else:
                new[name] = column.selectbox(label, s, s.index(int(value)), key=key)
    if any(abs(new[k] - q.what_if.values[k]) > 1e-9 for k in new):
        changed = q.model_copy(update={"what_if": Scenario(kind=q.what_if.kind, values=new), "notes": []})
        with st.spinner("Running it again"):
            state["ask-log"][-1] = assistant.answer(changed)
        st.rerun()


st.title("Ask NEXORA")
st.write(f"Ask in plain words about any of the six cities. If you don't name one, I use **{city.name}**. "
         "Every number comes from this app's own data, with its source.")
if gemini.key():
    st.caption("When fixed rules can't read a question, it goes to Google's Gemini to be sorted. Google may keep it and people there may read it, so don't type anything private.")
typed = st.chat_input("For example: will it rain in Chennai tomorrow?", max_chars=MOST, key="ask-text")
send(typed)
if text := state.pop("ask-new", None):
    last = state["ask-log"][-1].question if state["ask-log"] else None
    with st.spinner("Looking it up"):
        state["ask-log"].append(assistant.reply(text, city.id, last, state.get("ask-gemini", 0) < A_VISIT))
    if state["ask-log"][-1].question.read_by == "gemini":
        state["ask-gemini"] = state.get("ask-gemini", 0) + 1
    del state["ask-log"][:-KEEP]
    state["ask-count"] = state.get("ask-count", 0) + 1
    st.rerun()


def evidence(a: assistant.Answer) -> None:
    """The map and the sources behind the newest answer."""
    q, town = a.question, tools.city_of(a.question.city)
    spot = None
    if q.place and q.kind in ("now", "forecast", "flood", "scenario", "advice"):
        found, _ = places.search(q.place, town)
        spot = found[0] if found else None
    with look.panel(spot.name if spot else town.name, "location_on", f"Flood score by area, {'checked' if flood.checked(town.id) else 'experimental'} map", key="ask-map"):
        maps.show(town, shown=flood.areas(town.id)["score"], place=spot, key="ask", height=380, legend=maps.SCORE_LEGEND)
    with look.panel("Sources for this answer", "menu_book", key="ask-sources"):
        items = [{"name": s, "value": "", "note": f"{n} value{'s' if n > 1 else ''}"} for s, n in pd.Series([f.source for f in a.facts], dtype=str).value_counts().items()]
        if items:
            look.rows(items)
        for name, url in a.links:
            st.markdown(f"- [{name}]({url})")
        if not items and not a.links:
            st.write("This answer needed no source.")


if not state["ask-log"]:
    with look.panel("Try one of these", "lightbulb"):
        pair = st.columns(2)
        for i, text in enumerate(assistant.EXAMPLES):
            pair[i % 2].button(text, on_click=send, args=(text,), width="stretch", key=f"try-{text}")
else:
    talk, side = st.columns([2, 1.15])
    with talk:
        for i, a in enumerate(state["ask-log"]):
            with st.chat_message("user"):
                st.write(a.question.text.replace("$", "\\$"))
            with st.chat_message("assistant", avatar=":material/auto_awesome:"):
                show(a, state["ask-count"] - len(state["ask-log"]) + i, i == len(state["ask-log"]) - 1)
        st.button("Clear", on_click=lambda: state.update({"ask-log": []}), icon=":material/delete:")
    with side, st.container(key="ask-side"):
        newest = state["ask-log"][-1]
        if newest.question.kind not in ("other_city", "greeting", "unknown"):
            evidence(newest)
