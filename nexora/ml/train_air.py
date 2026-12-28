"""Train and test the PM2.5 forecast, one model per city.

    python -m nexora.ml.train_air FOLDER_WITH_AIR_HISTORY [city ...]

Checked first on last winter and on summer 2026 where the history allows, each
with training data from before it only. Then tested once on the newest 15% of days,
which the saved model never saw. Where a simple method won that test, it is used instead.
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

from nexora.config import ROOT, load_cities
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


def score(d: pd.DataFrame, limit: float) -> dict:
    d = d.dropna(subset=["target", *METHODS.values()])
    out = {"readings": len(d), "typical": round(float(d["target"].median()), 1)}
    high = d["target"] > limit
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


def split(df: pd.DataFrame, cut: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train on hours before the cut. Test only on forecasts made after it, so nothing learned overlaps the test."""
    return df[df["time"] < cut], df[df["t0"] >= cut].copy()


def main(folder: Path, city: str) -> None:
    air, weather = pd.read_parquet(folder / "pm25.parquet"), pd.read_parquet(folder / "weather.parquet")
    where = air.groupby("station")[["latitude", "longitude"]].first()
    g = F.grid(air)
    df = pd.concat([F.build(g, weather, where, h) for h in F.HORIZONS]).dropna(subset=["target"])
    days = np.sort(df["t0"].dt.normalize().unique())
    cut = pd.Timestamp(days[int(len(days) * 0.85)])

    # "Very bad" air is over 250 in Delhi, and the worst 5% of hours elsewhere
    limit = 250 if city == "delhi" else round(float(df[df["time"] < cut]["target"].quantile(0.95)))
    checks = {}
    for name, a, b in (("Last winter", "2025-12-01", "2026-02-15"), ("Summer 2026", "2026-06-01", str(cut.date()))):
        a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        before, part = df[df["time"] < a], df[(df["t0"] >= a) & (df["time"] < b)].copy()
        if len(before) < 20_000 or len(part) < 2_000:
            continue
        m = fit(before)
        part["model"] = predict(m, part)
        checks[name] = {str(h): score(part[part["horizon"] == h], limit) for h in F.HORIZONS}
        print(name, json.dumps(checks[name]))

    past, test = split(df, cut)
    model = fit(past)
    test["model"] = predict(model, test)
    result = {}
    for h in F.HORIZONS:
        d = test[test["horizon"] == h]
        result[str(h)] = {**score(d, limit), "gain_vs_latest_95": gain(d, "latest"), "gain_vs_day_mean_95": gain(d, "day_mean")}
    use = {h: min(METHODS, key=lambda k: r[k]["mae"]) for h, r in result.items()}
    meta = {"version": "v1", "city": city, "use": use, "high": limit, "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scikit_learn": sklearn.__version__, "start": str(df["t0"].min().date()), "test_from": str(cut.date()),
            "test_until": str(df["time"].max().date()), "stations": int(g.shape[1]), "training_rows": len(past),
            "checks": checks, "test": result}
    joblib.dump(model, MODELS / f"pm25_{city}.joblib", compress=3)
    (MODELS / f"pm25_{city}.json").write_text(json.dumps(meta, indent=2) + "\n")
    (MODELS / f"PM25_{city.upper()}.md").write_text(card(meta))
    print(card(meta))


def card(m: dict) -> str:
    names = {"latest": "Newest reading stays the same", "yesterday": "Same hour, a day earlier",
             "day_mean": "Average of the last 24 hours", "model": "**Model**"}

    name = next(c.name for c in load_cities() if c.id == m["city"])
    used = " and ".join(f"{names[m['use'][h]].strip('*').lower()} for {ahead}" for h, ahead in (("9", "6 h"), ("27", "24 h")))

    def rows(block, key="mae"):
        def one(v):
            return "-" if v is None else f"{v:.0f}" if v >= 20 else f"{v:.1f}"
        return "\n".join(f"| {n} | " + " | ".join(one(block[str(h)][k][key]) for h in F.HORIZONS) + " |"
                         for k, n in names.items())
    t = m["test"]
    a, b = t["9"], t["27"]
    city = "\n".join(f"| {n} | {a['city'][k]:.1f} | {b['city'][k]:.1f} |" for k, n in names.items())
    bias = [a["model"]["high_bias"], b["model"]["high_bias"]]
    bad = "There were no such hours in the test." if None in bias else (
        f"In those hours the model was off by {bias[0]:+.0f} and {bias[1]:+.0f} µg/m³ on average"
        + (", so **it underestimates the worst hours**." if max(bias) < 0 else "."))
    simple = ("latest", "yesterday", "day_mean")
    lost = [ahead for d, ahead in ((a, "6"), (b, "24")) if None not in bias
            and d["model"]["high_mae"] >= min(d[k]["high_mae"] for k in simple)]
    if lost:
        bad += f" A simple method did as well or better in those hours ({' and '.join(lost)} hours ahead)."
    unsure = [ahead for d, ahead in ((a, "6"), (b, "24"))
              if min(d["gain_vs_latest_95"][0], d["gain_vs_day_mean_95"][0]) <= 0]
    doubt = (f"\nThe gain {' and '.join(unsure)} hours ahead is small enough that it could be luck.\n" if unsure else "")
    head = "| Method | About 6 hours ahead | About 24 hours ahead |\n| --- | --- | --- |\n"
    winter = (f"## Last winter check (trained only on earlier data)\n\n{head}{rows(m['checks']['Last winter'])}\n\n"
              if "Last winter" in m["checks"] else "")
    return f"""# Model card: {name} PM2.5 forecast ({m['version']})

Predicts hourly PM2.5 at each {name} station, 9 and 27 hours after its newest reading. Readings arrive
about three hours late, so that is about 6 and 24 hours from now.

- Data: {m['stations']} OpenAQ stations, {m['start']} to {m['test_until']}, and Open-Meteo forecasts issued 24 hours ahead
- Method: scikit-learn histogram gradient boosting ({m['scikit_learn']}), {m['training_rows']:,} training rows
- Shown in the app: {used}
- Tested on {m['test_from']} to {m['test_until']}, which the saved model never saw

## Average miss on the test months, in µg/m³ (typical reading: {a['typical']:.0f})

One station:

{head}{rows(t)}

Middle of all stations:

{head}{city}

95% range for the error removed at one station, resampling weeks: against the newest reading,
{a['gain_vs_latest_95'][0]} to {a['gain_vs_latest_95'][1]} (6 h) and {b['gain_vs_latest_95'][0]} to {b['gain_vs_latest_95'][1]} (24 h);
against the 24-hour average, {a['gain_vs_day_mean_95'][0]} to {a['gain_vs_day_mean_95'][1]} and {b['gain_vs_day_mean_95'][0]} to {b['gain_vs_day_mean_95'][1]}.
{doubt}
## When the air was very bad (over {m['high']} µg/m³)

Average miss in those hours only:

{head}{rows(t, 'high_mae')}

{bad}

{winter}## Limits

- {name} only. It has less than two years of history, so few examples of severe air
- It does not know about fires, fireworks, dust storms or traffic bans
- Readings of 900 and above are left out as suspect, so true extremes may be missing
- Educational prototype. Not an official forecast, health advice or warning
"""


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for one in sys.argv[2:] or sorted(p.parent.name for p in root.glob("*/pm25.parquet")):
        main(root / one, one)
