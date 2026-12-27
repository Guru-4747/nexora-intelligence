"""Train, test and save the temperature and rain models.

    python -m nexora.ml.train FOLDER_WITH_TRAINING_DATA

Time order is never broken: oldest 70% to train, next 15% to choose, newest 15%
to test. The saved models never saw the test months.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression

from nexora.config import ROOT, load_cities
from nexora.ml import features as F

MODELS = ROOT / "models"
VERSION = "v1"
SHARED = dict(categorical_features=[f == "city" for f in F.FEATURES], early_stopping=False, random_state=0)
METHODS = {"raw": "fc_temp", "yesterday": "yesterday", "recent_bias": "recent_bias", "model": "model"}


def temperature_model():
    return HistGradientBoostingRegressor(loss="absolute_error", learning_rate=0.05, max_leaf_nodes=15,
                                         max_iter=400, l2_regularization=1, min_samples_leaf=100, **SHARED)


def rain_model():
    return HistGradientBoostingClassifier(learning_rate=0.03, max_leaf_nodes=8, max_iter=300,
                                          l2_regularization=5, min_samples_leaf=200, **SHARED)


def table(folder: Path) -> pd.DataFrame:
    fc = pd.read_parquet(folder / "forecasts.parquet")
    obs = pd.read_parquet(folder / "observations.parquet")
    return pd.concat([F.build(fc[fc["city_id"] == c], F.from_archive(obs[obs["city_id"] == c]), c)
                      for c in F.CITIES])


def split(df: pd.DataFrame):
    days = np.sort(df.index.normalize().unique())
    a, b = days[int(len(days) * 0.70)], days[int(len(days) * 0.85)]
    return df[df.index < a], df[(df.index >= a) & (df.index < b)], df[df.index >= b]


def errors(df: pd.DataFrame) -> dict:
    """Every method on the same hours."""
    d = df.dropna(subset=["temp", *METHODS.values()])
    out = {"hours": len(d)}
    for name, col in METHODS.items():
        e = d[col] - d["temp"]
        out[name] = {"mae": round(e.abs().mean(), 3), "rmse": round(float(np.sqrt((e ** 2).mean())), 3)}
    return out


def gain_interval(df: pd.DataFrame, versus: str) -> list:
    """95% range for how much smaller the model's error is, resampling whole weeks."""
    d = df.dropna(subset=["temp", *METHODS.values()])
    gain = (d[METHODS[versus]] - d["temp"]).abs() - (d["model"] - d["temp"]).abs()
    weeks = gain.groupby((d.index - d.index.min()).days // 7).agg(["sum", "size"]).to_numpy()
    pick = np.random.default_rng(0).integers(0, len(weeks), (2000, len(weeks)))
    s = weeks[pick].sum(axis=1)
    return [round(float(q), 3) for q in np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5])]


def climatology(train: pd.DataFrame, df: pd.DataFrame) -> np.ndarray:
    """How often it rained in this city, month and hour, pulled towards the city's average."""
    key = [train["city_id"], train.index.month, train.index.hour]
    g = train["rain"].groupby(key).agg(["sum", "size"])
    base = train.groupby("city_id")["rain"].mean()
    rate = (g["sum"] + 20 * base.reindex(g.index.get_level_values(0)).to_numpy()) / (g["size"] + 20)
    want = pd.MultiIndex.from_arrays([df["city_id"], df.index.month, df.index.hour])
    return rate.reindex(want).fillna(pd.Series(base).reindex(df["city_id"]).set_axis(want)).to_numpy()


def main(folder: Path) -> None:
    df = table(folder)
    train, val, test = split(df)
    y = lambda d: d.dropna(subset=["temp"])           # noqa: E731
    r = lambda d: d.dropna(subset=["rain"]).copy()    # noqa: E731

    # 1. Choose on the validation months: does each city do better with the model?
    m = temperature_model().fit(y(train)[F.FEATURES], y(train)["temp"] - y(train)["fc_temp"])
    val = val.assign(model=val["fc_temp"] + m.predict(val[F.FEATURES]))
    use = {}
    for c in F.CITIES:
        e = errors(val[val["city_id"] == c])
        use[c] = min(("raw", "recent_bias", "model"), key=lambda k: e[k]["mae"])

    # 2. Refit on everything before the test months, then test once.
    past = pd.concat([train, val])
    model = temperature_model().fit(y(past)[F.FEATURES], y(past)["temp"] - y(past)["fc_temp"])
    test = test.assign(model=test["fc_temp"] + model.predict(test[F.FEATURES]))
    temperature = {"all": errors(test), "use": use,
                   "gain_vs_raw_95": gain_interval(test, "raw"),
                   "gain_vs_recent_bias_95": gain_interval(test, "recent_bias"),
                   "cities": {c: errors(test[test["city_id"] == c]) for c in F.CITIES}}

    rp, rt = r(past), r(test)
    rain = rain_model().fit(rp[F.FEATURES], rp["rain"])
    simple = LogisticRegression().fit(np.log1p(rp[["fc_rain", "fc_rain_3h"]]), rp["rain"])
    rt["model_p"] = rain.predict_proba(rt[F.FEATURES])[:, 1]
    rt["climatology_p"] = climatology(rp, rt)
    rt["forecast_p"] = simple.predict_proba(np.log1p(rt[["fc_rain", "fc_rain_3h"]]))[:, 1]

    def brier(d):
        return {"hours": len(d), "rain_share": round(d["rain"].mean(), 4),
                **{k: round(((d[f"{k}_p"] - d["rain"]) ** 2).mean(), 5)
                   for k in ("climatology", "forecast", "model")}}
    bins = pd.cut(rt["model_p"], [0, 0.05, 0.1, 0.2, 0.4, 0.6, 1.0], include_lowest=True)
    reliability = [{"said": round(g["model_p"].mean(), 3), "happened": round(g["rain"].mean(), 3), "hours": len(g)}
                   for _, g in rt.groupby(bins, observed=True)]
    rain_scores = {"all": brier(rt), "reliability": reliability,
                   "cities": {c: brier(rt[rt["city_id"] == c]) for c in F.CITIES}}

    day = lambda t: t.strftime("%Y-%m-%d")  # noqa: E731
    meta = {"version": VERSION, "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scikit_learn": sklearn.__version__, "features": F.FEATURES,
            "train_until": day(val.index.min()), "choose_until": day(test.index.min()),
            "test_until": day(test.index.max()), "start": day(train.index.min()),
            "temperature": temperature, "rain": rain_scores}
    MODELS.mkdir(exist_ok=True)
    joblib.dump(model, MODELS / "temperature.joblib", compress=3)
    joblib.dump(rain, MODELS / "rain.joblib", compress=3)
    (MODELS / "metrics.json").write_text(json.dumps(meta, indent=2) + "\n")
    (MODELS / "MODEL_CARD.md").write_text(card(meta))
    print(card(meta))


def card(m: dict) -> str:
    t, rn = m["temperature"], m["rain"]
    names = {c.id: c.name for c in load_cities()}
    rows = "\n".join(
        f"| {names[c]} | {e['raw']['mae']:.2f} | {e['yesterday']['mae']:.2f} | {e['recent_bias']['mae']:.2f} "
        f"| {e['model']['mae']:.2f} | {e['hours']:,} |" for c, e in t["cities"].items())
    rain_rows = "\n".join(
        f"| {names[c]} | {e['rain_share']:.1%} | {e['climatology']:.4f} | {e['forecast']:.4f} | {e['model']:.4f} |"
        for c, e in rn["cities"].items())
    rel = "\n".join(f"| {b['said']:.0%} | {b['happened']:.0%} | {b['hours']:,} |" for b in rn["reliability"])
    a, lo, hi = t["all"], *t["gain_vs_raw_95"]
    blo, bhi = t["gain_vs_recent_bias_95"]
    ra = rn["all"]
    return f"""# Model card: airport weather, 24 hours ahead ({m['version']})

## What it does

- **Temperature:** predicts how wrong the 24-hour forecast will be at each airport, and corrects it
- **Rain:** gives the chance that an airport report mentions rain or drizzle in a given hour

Both are scikit-learn histogram gradient boosting models ({m['scikit_learn']}), one for all six airports.

## Data

- Forecasts: Open-Meteo Previous Runs API, issued 24 hours before each hour
- Truth: airport reports (METAR) from the Iowa State archive
- {m['start']} to {m['train_until']} to train, to {m['choose_until']} to choose settings, to {m['test_until']} to test
- No shuffling. A prediction uses no measurement newer than 25 hours before the hour it describes

## Temperature: average error in °C on the test months (smaller is better)

| City | Raw forecast | Same hour yesterday | Simple bias fix | Model | Hours |
| --- | --- | --- | --- | --- | --- |
{rows}
| **All** | **{a['raw']['mae']:.2f}** | **{a['yesterday']['mae']:.2f}** | **{a['recent_bias']['mae']:.2f}** | **{a['model']['mae']:.2f}** | {a['hours']:,} |

RMSE: raw {a['raw']['rmse']:.2f}, simple bias fix {a['recent_bias']['rmse']:.2f}, model {a['model']['rmse']:.2f}.
95% range for the improvement, resampling weeks: {lo:.2f} to {hi:.2f} °C over the raw forecast,
{blo:.2f} to {bhi:.2f} °C over the simple bias fix.

## Rain: Brier score on the test months (smaller is better)

| City | Hours with rain | Usual rate for month and hour | Forecast rain only | Model |
| --- | --- | --- | --- | --- |
{rain_rows}
| **All** | {ra['rain_share']:.1%} | **{ra['climatology']:.4f}** | **{ra['forecast']:.4f}** | **{ra['model']:.4f}** |

When the model says a chance, how often did it rain?

| Model said | It rained | Hours |
| --- | --- | --- |
{rel}

## Limits

- Airports only. It says nothing about conditions elsewhere in the city
- Airport temperatures are whole degrees, so an average error near 0.25 °C is the best possible
- Salem's airport mostly reports in the daytime, so its scores describe daytime hours
- The test covers one stretch of one year, not every season
- Open-Meteo changes its models over time, which can make the correction out of date
- Educational prototype. Not an official forecast or warning
"""


if __name__ == "__main__":
    main(Path(sys.argv[1]))
