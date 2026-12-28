"""ML forecast: tomorrow at the airport, and how often the model has been right."""
import pandas as pd
import streamlit as st

from nexora import charts, look, ui
from nexora.config import load_cities
from nexora.ml import predict
from nexora.ml.train import METHODS, MODELS

city = ui.current_city()
meta = predict.info()
test = meta["temperature"]
st.title(f"{city.name} ML forecast")
st.write(f"For {city.airport_name}. A machine-learning model learned from almost three years of past "
         "forecasts how they usually miss at each airport, and corrects them.")

with st.spinner("Running the model"):
    result, down = predict.outlook(city)
if down:
    st.warning("A live source did not answer. " + ("Showing the last result." if result else
               "The model needs recent airport reports and forecasts, so there is no prediction right now."))

if result is not None:
    ahead, scored = result.ahead, result.scored
    if result.best != "model":
        st.info("In this city a simpler method did better than the model in testing, so that one is shown.")

    if len(ahead):
        st.subheader("Next 24 hours")
        hottest, coolest, wettest = ahead["best"].idxmax(), ahead["best"].idxmin(), ahead["rain_p"].idxmax()
        a, b, c = st.columns(3)
        for column, title, value, when in (
                (a, "Warmest", f"{ahead['best'].max():.0f} °C", hottest),
                (b, "Coolest", f"{ahead['best'].min():.0f} °C", coolest),
                (c, "Highest hourly chance of rain", f"{ahead['rain_p'].max():.0%}", wettest)):
            look.tile(column, title, value, *{"W": ("amber", "thermostat", "city"), "C": ("cyan", "ac_unit", "wind"), "H": ("blue", "rainy", "rain")}[title[0]],
                      ":violet-badge[Forecast]", f"At {ui.clock(when, city)}")

    with look.panel("Measured, raw forecast and model", "show_chart", city.airport_name):
        st.plotly_chart(charts.model_forecast(result, city, ui.is_dark()), width="stretch", key="model")
    st.caption("Both forecast lines show what was predicted 24 hours before each hour, "
               "so the past part is a fair check against what happened.")

    st.subheader("The last 7 days, scored live")
    if len(scored) < 24:
        st.write("Not enough airport reports in the last 7 days to score this city fairly.")
    else:
        miss = {k: (scored[col] - scored["temp"]).abs().mean() for k, col in METHODS.items()}
        for column, (key, title) in zip(st.columns(3), [
                ("model", "Model"), ("raw", "Raw forecast"), ("yesterday", "Same hour yesterday")]):
            look.tile(column, f"{title}: average miss", f"{miss[key]:.1f} °C", {"model": "green", "raw": "amber", "yesterday": "blue"}[key], "target", "net")
        won = miss["model"] < miss["raw"]
        st.caption(f"{len(scored)} hours compared. The model was {'closer' if won else 'not closer'} than the "
                   "raw forecast this week. One week is a small sample; the test below is stronger evidence.")

    if len(ahead):
        with look.panel("Chance of rain, hour by hour", "umbrella"):
            st.plotly_chart(charts.rain_chance(ahead, city, ui.is_dark()), width="stretch", key="rain-chance")
        st.caption("Chance that the airport reports rain or drizzle in that hour.")

st.subheader("The full test")
total = test["all"]
st.write(f"On {total['hours']:,} hours from {pd.Timestamp(meta['choose_until']):%d %b %Y} to "
         f"{pd.Timestamp(meta['test_until']):%d %b %Y}, which the model never saw, it missed by "
         f"**{total['model']['mae']:.2f} °C** on average. The raw forecast missed by "
         f"**{total['raw']['mae']:.2f} °C**.")
names = {c.id: c.name for c in load_cities()}
st.dataframe(pd.DataFrame([{
    "City": names[c], "Raw forecast": e["raw"]["mae"], "Same hour yesterday": e["yesterday"]["mae"],
    "Simple bias fix": e["recent_bias"]["mae"], "Model": e["model"]["mae"], "Hours tested": e["hours"]}
    for c, e in test["cities"].items()]), hide_index=True, width="stretch",
    column_config={k: st.column_config.NumberColumn(format="%.2f °C") for k in
                   ("Raw forecast", "Same hour yesterday", "Simple bias fix", "Model")})
st.caption("Average miss in °C. Smaller is better.")
with st.expander("Model card: data, method, rain scores and limits"):
    st.markdown((MODELS / "MODEL_CARD.md").read_text(encoding="utf-8").split("\n", 1)[1])
