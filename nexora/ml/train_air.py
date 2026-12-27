"""Train and test the Delhi PM2.5 forecast.

    python -m nexora.ml.train_air FOLDER_WITH_AIR_HISTORY

Checked first on last winter and on summer 2026, each with training data from
before it only. Then tested once on the newest 15% of days, which the saved
model never saw.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor

from nexora.config import ROOT
from nexora.ml import air_features as F

MODELS = ROOT / "models"
METHODS = {"latest": "v0", "yesterday": "same_hour", "day_mean": "mean24", "model": "model"}


def starting_point(d: pd.DataFrame) -> pd.Series:
    """Between the newest reading and the last day's mean. The model learns the change from here."""
    return np.sqrt((d["mean24"].fillna(d["v0"]) + 1) * (d["v0"] + 1)) - 1


def fit(d: pd.DataFrame):
    m = HistGradientBoostingRegressor(loss="absolute_error", learning_rate=0.04, max_leaf_nodes=12, max_iter=400,
                                      min_samples_leaf=500, l2_regularization=10, early_stopping=False, random_state=0)
    return m.fit(d[F.FEATURES], np.log1p(d["target"]) - np.log1p(starting_point(d)))


def predict(model, d: pd.DataFrame) -> np.ndarray:
    return np.maximum(0, np.expm1(model.predict(d[F.FEATURES]) + np.log1p(starting_point(d))))


def score(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["target", *METHODS.values()])
    out = {"readings": len(d), "typical": round(float(d["target"].median()), 1)}
    high = d["target"] > 250
    for k, c in METHODS.items():
        e = d[c] - d["target"]
        out[k] = {"mae": round(float(e.abs().mean()), 1),
                  "high_mae": round(float(e[high].abs().mean()), 1) if high.any() else None,
                  "high_bias": round(float(e[high].mean()), 1) if high.any() else None}
    out["high_readings"] = int(high.sum())
    mid = d.groupby("time")[["target", *METHODS.values()]].median()
    out["city"] = {k: round(float((mid[c] - mid["target"]).abs().mean()), 1) for k, c in METHODS.items()}
    return out


def gain(d: pd.DataFrame, versus: str) -> list:
    """95% range of the error removed, resampling whole weeks."""
    d = d.dropna(subset=["target", *METHODS.values()])
    g = (d[METHODS[versus]] - d["target"]).abs() - (d["model"] - d["target"]).abs()
    w = g.groupby((d["time"] - d["time"].min()).dt.days // 7).agg(["sum", "size"]).to_numpy()
    s = w[np.random.default_rng(0).integers(0, len(w), (2000, len(w)))].sum(axis=1)
    return [round(float(q), 1) for q in np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5])]


def main(folder: Path) -> None:
    air, weather = pd.read_parquet(folder / "pm25.parquet"), pd.read_parquet(folder / "weather.parquet")
    where = air.groupby("station")[["latitude", "longitude"]].first()
    g = F.grid(air)
    df = pd.concat([F.build(g, weather, where, h) for h in F.HORIZONS]).dropna(subset=["target"])
    days = np.sort(df["t0"].dt.normalize().unique())
    cut = pd.Timestamp(days[int(len(days) * 0.85)])

    checks = {}
    for name, a, b in (("Last winter", "2025-12-01", "2026-02-15"), ("Summer 2026", "2026-06-01", str(cut.date()))):
        a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        m, part = fit(df[df["time"] < a]), df[(df["t0"] >= a) & (df["time"] < b)].copy()
        part["model"] = predict(m, part)
        checks[name] = {str(h): score(part[part["horizon"] == h]) for h in F.HORIZONS}
        print(name, json.dumps(checks[name]))

    past, test = df[df["time"] < cut], df[df["t0"] >= cut].copy()
    model = fit(past)
    test["model"] = predict(model, test)
    result = {}
    for h in F.HORIZONS:
        d = test[test["horizon"] == h]
        result[str(h)] = {**score(d), "gain_vs_latest_95": gain(d, "latest"), "gain_vs_day_mean_95": gain(d, "day_mean")}
    meta = {"version": "v1", "city": "delhi", "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scikit_learn": sklearn.__version__, "start": str(df["t0"].min().date()), "test_from": str(cut.date()),
            "test_until": str(df["time"].max().date()), "stations": int(g.shape[1]), "training_rows": len(past),
            "checks": checks, "test": result}
    joblib.dump(model, MODELS / "pm25_delhi.joblib", compress=3)
    (MODELS / "pm25_delhi.json").write_text(json.dumps(meta, indent=2) + "\n")
    (MODELS / "PM25_MODEL_CARD.md").write_text(card(meta))
    print(card(meta))


def card(m: dict) -> str:
    names = {"latest": "Newest reading stays the same", "yesterday": "Same hour, a day earlier",
             "day_mean": "Average of the last 24 hours", "model": "**Model**"}

    def rows(block, key="mae"):
        return "\n".join(f"| {n} | " + " | ".join(f"{block[str(h)][k][key]:.0f}" for h in F.HORIZONS) + " |"
                         for k, n in names.items())
    t = m["test"]
    a, b = t["9"], t["27"]
    city = "\n".join(f"| {n} | {a['city'][k]:.0f} | {b['city'][k]:.0f} |" for k, n in names.items())
    head = "| Method | About 6 hours ahead | About 24 hours ahead |\n| --- | --- | --- |\n"
    return f"""# Model card: Delhi PM2.5 forecast ({m['version']})

Predicts hourly PM2.5 at each Delhi station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: {m['stations']} OpenAQ stations, {m['start']} to {m['test_until']}, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting ({m['scikit_learn']}), {m['training_rows']:,} training rows
- Tested on {m['test_from']} to {m['test_until']}, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: {a['typical']:.0f})

One station:

{head}{rows(t)}

Middle of all stations:

{head}{city}

95% range for the error removed at one station, resampling weeks: against the newest reading,
{a['gain_vs_latest_95'][0]} to {a['gain_vs_latest_95'][1]} (6 h) and {b['gain_vs_latest_95'][0]} to {b['gain_vs_latest_95'][1]} (24 h);
against the 24-hour average, {a['gain_vs_day_mean_95'][0]} to {a['gain_vs_day_mean_95'][1]} and {b['gain_vs_day_mean_95'][0]} to {b['gain_vs_day_mean_95'][1]}.

## When the air was very bad (over 250 µg/m³)

Average miss in those hours only:

{head}{rows(t, 'high_mae')}

On average the model said
{-a['model']['high_bias']:.0f} and {-b['model']['high_bias']:.0f} µg/m³ too little, so **it underestimates the worst hours**.

## Last winter check (trained only on earlier data)

{head}{rows(m['checks']['Last winter'])}

## Limits

- Delhi only. It has less than two years of history, so few examples of severe winter air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
"""


if __name__ == "__main__":
    main(Path(sys.argv[1]))
