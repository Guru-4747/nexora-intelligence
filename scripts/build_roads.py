"""Turn downloaded roads into the small network the app uses.

    pip install shapely && python scripts/build_roads.py FOLDER_WITH_ROADS_DATA [city ...]

Writes maps/<city>_roads.npz: junctions, one row per stretch of road between junctions, and its shape.
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nexora.config import load_cities  # noqa: E402
from nexora.roads import KINDS  # noqa: E402


def metres(p: np.ndarray) -> float:
    d = np.diff(np.radians(p), axis=0)
    return float((6371000 * np.hypot(d[:, 0], d[:, 1] * np.cos(np.radians(p[0, 0])))).sum())


def build(folder: Path, city) -> None:
    with gzip.open(folder / f"{city.id}.json.gz", "rt", encoding="utf-8") as f:
        ways = [w for w in json.load(f) if w["t"].get("access") not in ("no", "private")
                and w["t"].get("motor_vehicle") not in ("no", "private")]
    used = Counter(n for w in ways for n in w["n"])
    for w in ways:
        used[w["n"][0]] += 1
        used[w["n"][-1]] += 1
    index, at, names, rows, shapes = {}, [], {"": 0}, [], []

    def node(i, p):
        if i not in index:
            index[i] = len(at)
            at.append(p)
        return index[i]

    for w in ways:
        t = w["t"]
        kind = t["highway"].removesuffix("_link")
        link = t["highway"].endswith("_link")
        name = " ".join((t.get("name:en") or t.get("name") or t.get("ref") or "").split())[:70]
        label = names.setdefault(name, len(names))
        way = {"yes": 1, "1": 1, "true": 1, "-1": -1, "reverse": -1}.get(
            t.get("oneway"), 1 if t.get("junction") in ("roundabout", "circular") or (kind == "motorway" and t.get("oneway") != "no") else 0)
        start = 0
        for i in range(1, len(w["n"])):
            if used[w["n"][i]] > 1 or i == len(w["n"]) - 1:
                g = np.array(w["g"][start:i + 1])
                a, b = node(w["n"][start], w["g"][start]), node(w["n"][i], w["g"][i])
                if a != b or len(g) > 3:
                    if way == -1:
                        a, b, g = b, a, g[::-1]
                    m = metres(g)
                    if len(g) > 2:
                        g = np.array(LineString(g).simplify(0.00004).coords)
                    rows.append((a, b, m, KINDS.index(kind), way != 0, label, link))
                    shapes.append(np.round(g * 1e5).astype(np.int32))
                start = i
    r = np.array([x[:5] for x in rows])
    a, b, one = r[:, 0].astype(int), r[:, 1].astype(int), r[:, 4].astype(bool)
    s, d = np.r_[a, b[~one]], np.r_[b, a[~one]]
    # Keep the part of the network where every junction can reach every other one.
    _, group = connected_components(coo_matrix((np.ones(len(s)), (s, d)), shape=(len(at), len(at))), connection="strong")
    big = np.bincount(group).argmax()
    keep = np.flatnonzero((group[a] == big) & (group[b] == big))
    nodes = np.unique(np.r_[a[keep], b[keep]])
    new = np.full(len(at), -1)
    new[nodes] = np.arange(len(nodes))
    label = np.array([x[5] for x in rows])[keep]
    seen = np.unique(label)
    listed = np.array(list(names), dtype=object)[seen]
    shapes = [shapes[i] for i in keep]
    size = np.array([len(x) for x in shapes])
    points = np.concatenate(shapes)
    first = np.r_[0, np.cumsum(size)[:-1]]
    step = np.diff(points, axis=0, prepend=points[:1])
    step[first] = 0
    np.savez_compressed(
        ROOT / f"maps/{city.id}_roads.npz", node=np.round(np.array(at)[nodes] * 1e5).astype(np.int32),
        a=new[a[keep]].astype(np.int32), b=new[b[keep]].astype(np.int32), metres=np.round(r[keep, 2] * 10).astype(np.int32),
        kind=r[keep, 3].astype(np.int8), oneway=one[keep], name=np.searchsorted(seen, label).astype(np.int32),
        link=np.array([x[6] for x in rows])[keep], names="\n".join(listed), size=size.astype(np.int16),
        origin=points[first], step=step.astype(np.int16))
    print(city.name, f"{len(nodes):,} junctions, {len(keep):,} stretches of {len(rows):,}, {len(listed):,} names,",
          f"{(ROOT / f'maps/{city.id}_roads.npz').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    for one_city in load_cities():
        if not sys.argv[2:] or one_city.id in sys.argv[2:]:
            build(Path(sys.argv[1]), one_city)
