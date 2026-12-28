"""Build maps/<city>_flood.geojson, and check it where a list of flood-prone places exists.

    pip install h3 scipy      (and pdftotext from Poppler)
    python scripts/build_flood_map.py FOLDER_WITH_FLOOD_DATA [city ...]
"""
import heapq
import json
import re
import subprocess
import sys
from pathlib import Path

import h3
import numpy as np
import pandas as pd
import yaml
from scipy import ndimage
from scipy.spatial import cKDTree
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, cross_val_predict

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nexora.config import load_cities  # noqa: E402

RES = 8                          # H3 cells of about 0.7 km²
M = np.array([110574.0, 108470.0])   # metres per degree of latitude and longitude, set for each city
# OpenStreetMap areas that make up each city. Salem city has none there, so it uses a circle
CIRCLE_KM = 10
BOUNDARY = {"bengaluru": [19369533, 19369534, 19369535, 19369536, 19369537], "chennai": [1766358],
            "mumbai": [7888990], "delhi": [1942586], "hyderabad": [7868535]}


def city_cells(areas: list, wanted: list) -> list:
    """Cells whose centre is inside the city."""
    cells = set()
    for e in areas:
        if e["id"] not in wanted:
            continue
        parts = [[(q["lat"], q["lon"]) for q in m["geometry"]] for m in e["members"]
                 if m["type"] == "way" and m.get("role") == "outer" and "geometry" in m]
        while parts:
            ring = parts.pop(0)
            while ring[0] != ring[-1]:
                k = next((i for i, s in enumerate(parts) if ring[-1] in (s[0], s[-1])), None)
                if k is None:
                    break
                s = parts.pop(k)
                ring += (s if s[0] == ring[-1] else s[::-1])[1:]
            if len(ring) < 4 or ring[0] != ring[-1]:
                continue
            cells |= set(h3.h3shape_to_cells(h3.LatLngPoly(ring), RES))
    return sorted(cells)


def flood_points(pdf: Path) -> pd.DataFrame:
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    rows, severe = [], False
    for line in text.splitlines():
        severe = True if "Severely Vul" in line else False if "Moderately Vul" in line else severe
        m = re.search(r"\b(1[23]\.\d{2,})\s+(77\.\d{2,})", line)
        if m:
            rows.append((float(m[1]), float(m[2]), severe))
    df = pd.DataFrame(rows, columns=["lat", "lon", "severe"])
    return df.assign(cell=[h3.latlng_to_cell(a, b, RES) for a, b in zip(df["lat"], df["lon"])])


def drainage(g: np.ndarray, area: float):
    """Fill hollows, then find where water from each pixel goes and how much passes through (km²)."""
    h, w = g.shape
    done, parent = np.zeros((h, w), bool), np.full(h * w, -1)
    edge = [(i, j) for i in range(h) for j in range(w) if i in (0, h - 1) or j in (0, w - 1)]
    queue, order = [], []
    for i, j in edge:
        done[i, j] = True
        heapq.heappush(queue, (g[i, j], i, j))
    while queue:
        v, i, j = heapq.heappop(queue)
        order.append(i * w + j)
        for k in range(max(0, i - 1), min(h, i + 2)):
            for m in range(max(0, j - 1), min(w, j + 2)):
                if not done[k, m]:
                    done[k, m], parent[k * w + m] = True, i * w + j
                    heapq.heappush(queue, (max(g[k, m], v + 1e-4), k, m))
    flow = np.full(h * w, area)
    for c in order[::-1]:
        if parent[c] >= 0:
            flow[parent[c]] += flow[c]
    channel = flow > 1.0
    base = np.where(channel, g.ravel(), np.nan)
    for c in order:
        if np.isnan(base[c]):
            base[c] = base[parent[c]] if parent[c] >= 0 else g.ravel()[c]
    return flow.reshape(h, w), np.maximum(0, g.ravel() - base).reshape(h, w)


def terrain(folder: Path, osm: list, cells: list) -> pd.DataFrame:
    d = np.load(folder / "dem.npz")
    z, west, north, dx, dy = d["z"], *(float(d[k]) for k in ("west", "north", "dx", "dy"))
    h, w = z.shape[0] // 3, z.shape[1] // 3
    # 90 m pixels from the lower heights in each, so buildings and trees count less.
    g = np.percentile(z[:h * 3, :w * 3].reshape(h, 3, w, 3).transpose(0, 2, 1, 3).reshape(h, w, 9), 20, axis=2)
    g = ndimage.gaussian_filter(g.astype(float), 0.7)
    cy, cx = 3 * dy * M[0], 3 * dx * M[1]
    if cx < 60 or cx > 120:
        raise SystemExit(f"unexpected pixel width {cx:.0f} m")
    flow, above = drainage(g, cx * cy / 1e6)
    around = ndimage.uniform_filter(g, 2 * int(1500 / cx) + 1)

    points = []
    for e in osm:
        if "waterway" not in e.get("tags", {}) or "geometry" not in e:
            continue
        xy = np.array([(q["lat"], q["lon"]) for q in e["geometry"]])
        for a, b in zip(xy, xy[1:]):
            n = max(1, int(np.hypot(*((b - a) * M)) // 40))
            points.append(a + (b - a) * (np.arange(n) / n)[:, None])
    lat = north - (np.arange(h) * 3 + 1.5) * dy
    lon = west + (np.arange(w) * 3 + 1.5) * dx
    p = np.array(np.meshgrid(lat, lon, indexing="ij")).reshape(2, -1).T
    px = pd.DataFrame({"height": g.ravel(), "below": (around - g).ravel(), "above": above.ravel(),
                       "flow": flow.ravel(), "sea": (np.abs(z[:h * 3, :w * 3]).reshape(h, 3, w, 3).max(axis=(1, 3)) < 0.05).ravel(), "drain": cKDTree(np.vstack(points) * M).query(p * M)[0]})
    px["cell"] = [h3.latlng_to_cell(a, b, RES) for a, b in p]
    q = px[px["cell"].isin(set(cells)) & ~px["sea"]].groupby("cell")
    land = q.size() / px.groupby("cell").size()
    return pd.DataFrame({"land": land, "height_m": q["height"].mean(), "below_m": q["below"].mean(), "above_drain_m": q["above"].mean(),
                         "drain_m": q["drain"].mean(), "upstream_km2": q["flow"].max()})


def check(score: np.ndarray, points: np.ndarray) -> dict:
    hit, rng = points > 0, np.random.default_rng(0)
    boot = [roc_auc_score(hit[i], score[i]) for i in (rng.integers(0, len(hit), len(hit)) for _ in range(500))]
    return {"auc": round(roc_auc_score(hit, score), 3), "auc_95": [round(float(v), 2) for v in np.percentile(boot, [2.5, 97.5])],
            "points_in_top_fifth": round(float(points[score >= np.quantile(score, 0.8)].sum() / points.sum()), 3)}


def listed(city: str, folder: Path) -> tuple[pd.DataFrame, dict]:
    """Flood-prone places published for this city, and where they come from."""
    if city == "bengaluru":
        return flood_points(folder / "bbmp_2020.pdf"), {
            "by": "BBMP", "year": 2020, "exact": True,
            "url": "https://citizenmatters.in/bengaluru-rain-flooding-stormwater-drains-vulnerable-areas-list/"}
    path = ROOT / f"maps/lists/{city}.csv"
    if path.exists():
        df = pd.read_csv(path)
        df["severe"] = False
        source = json.loads((ROOT / "maps/lists/sources.json").read_text(encoding="utf-8"))[city]
        return df.assign(cell=[h3.latlng_to_cell(a, b, RES) for a, b in zip(df["lat"], df["lon"])]), source
    return pd.DataFrame(columns=["lat", "lon", "severe", "cell"]), {}


def build(folder: Path, city: str) -> None:
    global M
    centre = next(c for c in load_cities() if c.id == city)
    M = np.array([110574.0, 111320 * np.cos(np.radians(centre.latitude))])
    osm = json.loads((folder / "osm.json").read_text(encoding="utf-8"))
    if city in BOUNDARY:
        cells = city_cells(json.loads((folder / "areas.json").read_text(encoding="utf-8")), BOUNDARY[city])
    else:
        disk = h3.grid_disk(h3.latlng_to_cell(centre.latitude, centre.longitude, RES), 20)
        cells = [c for c in disk if h3.great_circle_distance(
            h3.cell_to_latlng(c), (centre.latitude, centre.longitude)) <= CIRCLE_KM]
    df = terrain(folder, osm, cells)
    df = df[df["land"] >= 0.3]
    weights = yaml.safe_load((ROOT / "config/flood.yaml").read_text(encoding="utf-8"))["weights"]
    rank = pd.DataFrame({"low": df["below_m"], "above_drain": -df["above_drain_m"], "near_drain": -df["drain_m"],
                         "upstream": df["upstream_km2"]}).rank(pct=True)
    raw = sum(rank[k] * w for k, w in weights.items())
    df["score"] = (raw.rank(pct=True) * 100).round().astype(int)
    pts, source = listed(city, folder)
    inside = pts[pts["cell"].isin(df.index)]
    df["reported"] = inside["cell"].value_counts().reindex(df.index).fillna(0).astype(int)
    df["severe"] = inside[inside["severe"].astype(bool)]["cell"].value_counts().reindex(df.index).fillna(0).astype(int)
    meta = {"city": city, "cells": len(df), "km2": round(sum(h3.cell_area(c) for c in df.index)),
            "coastal": any(e.get("tags", {}).get("natural") == "coastline" for e in osm), "list": source}
    if len(inside):
        n, hit = df["reported"].to_numpy(), (df["reported"] > 0).to_numpy()
        band = pd.cut(df["score"], [-1, 20, 40, 60, 80, 100], labels=["0-20", "21-40", "41-60", "61-80", "81-100"])
        g = df.groupby(band, observed=True)["reported"]
        meta |= {"points_listed": len(pts), "points_inside": len(inside), "cells_with_points": int(hit.sum()),
                 "score": check(raw.to_numpy(), n),
                 "without_near_drain": check(rank[["low", "above_drain", "upstream"]].mean(axis=1).to_numpy(), n),
                 "bands": [{"band": b, "cells": int(c), "points": int(s), "cells_with_points": round(float(k), 3)}
                           for b, c, s, k in zip(g.size().index, g.size(), g.sum(), g.apply(lambda x: (x > 0).mean()))]}
        if hit.sum() >= 100:
            blocks = pd.factorize(pd.Series([h3.cell_to_parent(c, 6) for c in df.index]))[0]
            fitted = cross_val_predict(LogisticRegression(), rank, hit, groups=blocks, cv=GroupKFold(8),
                                       method="predict_proba")[:, 1]
            meta["fitted_on_other_areas"] = check(fitted, n)
        inside[["lat", "lon", "severe"]].to_csv(ROOT / f"maps/{city}_flood_points.csv", index=False)
    (ROOT / "maps").mkdir(exist_ok=True)
    (ROOT / f"maps/{city}_flood.json").write_text(json.dumps(meta, indent=2) + "\n")
    features = []
    for c, r in df.iterrows():
        ring = [[round(b, 5), round(a, 5)] for a, b in h3.cell_to_boundary(c)]
        lat, lon = h3.cell_to_latlng(c)
        features.append({"type": "Feature", "id": c, "geometry": {"type": "Polygon", "coordinates": [ring + ring[:1]]},
                         "properties": {"lat": round(lat, 5), "lon": round(lon, 5), "score": int(r["score"]),
                                        **{f"rank_{k}": round(float(rank.at[c, k]), 3) for k in rank},
                                        "height_m": round(r["height_m"]), "below_m": round(r["below_m"], 1),
                                        "above_drain_m": round(r["above_drain_m"], 1), "drain_m": round(r["drain_m"]),
                                        "upstream_km2": round(r["upstream_km2"], 1),
                                        "reported": int(r["reported"]), "severe": int(r["severe"])}})
    (ROOT / f"maps/{city}_flood.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")))
    print(json.dumps({k: v for k, v in meta.items() if k != "bands"}))
    print(df[["height_m", "below_m", "above_drain_m", "drain_m", "upstream_km2"]].describe().loc[["min", "50%", "max"]].round(1).to_string())


if __name__ == "__main__":
    for name in sys.argv[2:] or [c.id for c in load_cities()]:
        build(Path(sys.argv[1]) / name, name)
