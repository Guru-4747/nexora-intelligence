"""Ask NEXORA: questions in plain words, answered from the app's own data."""
import pandas as pd
import streamlit as st

from nexora import assistant, gemini, ui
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


def show(a: assistant.Answer, n: int, newest: bool) -> None:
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
if not state["ask-log"]:
    st.markdown("**Try one of these**")
    pair = st.columns(2)
    for i, text in enumerate(assistant.EXAMPLES):
        pair[i % 2].button(text, on_click=send, args=(text,), width="stretch", key=f"try-{text}")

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

for i, a in enumerate(state["ask-log"]):
    with st.chat_message("user"):
        st.write(a.question.text.replace("$", "\\$"))
    with st.chat_message("assistant"):
        show(a, state["ask-count"] - len(state["ask-log"]) + i, i == len(state["ask-log"]) - 1)
if state["ask-log"]:
    st.button("Clear", on_click=lambda: state.update({"ask-log": []}), icon=":material/delete:")
