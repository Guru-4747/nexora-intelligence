"""Road closures: the best way round when a stretch of road is shut.

Times use one assumed speed per kind of road. They are not live traffic.
"""
import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import lru_cache

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from nexora.config import ROOT

KINDS = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"]
SPEED = np.array([70, 40, 28, 25, 22, 18, 14, 8]) / 3.6   # assumed daytime city speeds, km/h to m/s
MAIN = 5  # kinds before this one are main roads
SHORT = {"orr": "outer ring road", "irr": "inner ring road", "omr": "old mahabalipuram road", "ecr": "east coast road",
         "weh": "western express highway", "eeh": "eastern express highway", "nh": "national highway",
         "mg road": "mahatma gandhi road", "gst road": "grand southern trunk road", "rd": "road", "st": "street", "hwy": "highway"}


@dataclass
class Route:
    metres: float
    seconds: float
    edges: np.ndarray      # stretches used, in order
    path: np.ndarray       # latitude, longitude
    via: list              # (road name, metres), in order


@dataclass
class Way:
    """One direction of traffic past the closure: the usual way and the way round."""
    heading: str
    shut: float            # metres of the usual way that are closed
    before: Route
    after: Route | None


@dataclass
class Closure:
    road: str
    closed: np.ndarray     # indexes of the shut stretches
    ways: list = field(default_factory=list)
    tested: int = 0        # journeys compared
    lost: list = field(default_factory=list)   # extra seconds for each affected journey
    cut: int = 0           # journeys with no way left
    problem: str = ""
    shapes: list = field(default_factory=list)


class Network:
    def __init__(self, city_id: str):
        z = np.load(ROOT / f"maps/{city_id}_roads.npz", allow_pickle=False)
        self.node = z["node"] / 1e5
        self.a, self.b, self.metres = z["a"], z["b"], np.maximum(z["metres"] / 10, 1.0)
        self.kind, self.oneway, self.name = z["kind"], z["oneway"], z["name"]
        self.names = str(z["names"]).split("\n")
        self.first = np.r_[0, np.cumsum(z["size"].astype(np.int64))]
        # Shapes are stored as small steps from each stretch's first point.
        total = np.cumsum(z["step"].astype(np.int64), axis=0)
        start = np.repeat(total[self.first[:-1]] - z["origin"], z["size"], axis=0)
        self.point = ((total - start) / 1e5).astype(np.float64)
        self.link = z["link"]
        slow = np.where(self.link, 0.7, 1.0)
        self.seconds = self.metres / (SPEED[self.kind] * slow) + 4   # 4 s for the junction at the end
        both = np.flatnonzero(~self.oneway)
        n = len(self.a)
        self.s = np.r_[self.a, self.b[both]]
        self.d = np.r_[self.b, self.a[both]]
        self.edge = np.r_[np.arange(n), both]
        self.back = np.r_[np.zeros(n, bool), np.ones(len(both), bool)]
        self.street = np.zeros(len(self.node), bool)
        street = (self.kind >= 2) & ~z["link"]
        self.street[np.r_[self.a[street], self.b[street]]] = True
        self.middle = (self.node[self.a] + self.node[self.b]) / 2

    def shape(self, e: int) -> np.ndarray:
        return self.point[self.first[e]:self.first[e + 1]]

    def graph(self, closed=()):
        """The network without the closed stretches. Where two roads join the same junctions, the faster one counts."""
        open_ = np.ones(len(self.a), bool)
        open_[np.asarray(closed, int)] = False
        k = np.flatnonzero(open_[self.edge])
        w = self.seconds[self.edge[k]]
        k = k[np.lexsort((w, self.d[k], self.s[k]))]
        pair = self.s[k].astype(np.int64) * len(self.node) + self.d[k]
        k = k[np.r_[True, pair[1:] != pair[:-1]]]
        n = len(self.node)
        m = csr_matrix((self.seconds[self.edge[k]], (self.s[k], self.d[k])), shape=(n, n))
        return m, dict(zip(pair[np.r_[True, pair[1:] != pair[:-1]]].tolist(), k.tolist()))

    def route(self, graph, start: int, end: int, tree=None) -> Route | None:
        m, pick = graph
        dist, prev = tree if tree is not None else dijkstra(m, indices=start, return_predecessors=True)
        if not np.isfinite(dist[end]):
            return None
        nodes = [end]
        while nodes[-1] != start:
            nodes.append(int(prev[nodes[-1]]))
        nodes.reverse()
        n, used, parts, via = len(self.node), [], [], []
        for u, v in zip(nodes, nodes[1:]):
            k = pick[u * n + v]
            e = int(self.edge[k])
            g = self.shape(e)
            used.append(e)
            parts.append(g[::-1] if self.back[k] else g)
            name = self.names[self.name[e]]
            if via and via[-1][0] == name:
                via[-1][1] += float(self.metres[e])
            else:
                via.append([name, float(self.metres[e])])
        used = np.array(used, int)
        path = np.concatenate(parts) if parts else self.node[[start]]
        return Route(float(self.metres[used].sum()), float(dist[end]), used, path, [tuple(v) for v in via])

    def near(self, lat: float, lon: float) -> np.ndarray:
        """Metres from a point to the middle of every stretch."""
        return _metres(self.middle, lat, lon)

    def nearest_node(self, lat: float, lon: float) -> int:
        """The nearest junction on an ordinary street, so a trip doesn't start on a flyover."""
        return int(np.where(self.street, _metres(self.node, lat, lon), np.inf).argmin())


def distance(a, b) -> float:
    """Metres between two points."""
    return float(_metres(np.array([a]), *b)[0])


def _metres(p: np.ndarray, lat: float, lon: float) -> np.ndarray:
    return np.hypot(p[:, 0] - lat, (p[:, 1] - lon) * np.cos(np.radians(lat))) * 111195


@lru_cache(maxsize=2)   # each city takes tens of MB, and the free server has little memory
def network(city_id: str) -> Network:
    return Network(city_id)


def plain(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    for k, v in SHORT.items():
        s = re.sub(rf"\b{k}\b", v, s)
    return s


@lru_cache(maxsize=6)
def _by_plain(city_id: str) -> dict:
    out = {}
    for i, n in enumerate(network(city_id).names):
        if n:
            out.setdefault(plain(n), []).append(i)
    return out


def find_road(city_id: str, text: str, lat: float | None = None, lon: float | None = None) -> list[int]:
    """Name numbers for a typed road. With a place, a road of that name nearby wins."""
    want, table = plain(text), _by_plain(city_id)
    if not want:
        return []
    keys = [want] if want in table else []
    keys += [k for k in table if k != want and re.search(rf"\b{re.escape(want)}\b", k)
             and not re.search(r"\b(ramp|flyover|service|underpass)\b", k)]
    if not keys and len(want) >= 9:   # short names like "SP Road" have too many near misses
        keys = [k for k in get_close_matches(want, table, 5, 0.8) if k[0] == want[0]]
    ids = [i for k in keys for i in table[k]]
    if ids and lat is not None:
        net = network(city_id)
        rows = np.flatnonzero(np.isin(net.name, ids))
        far = net.near(lat, lon)[rows]
        ids = sorted(set(net.name[rows[far <= max(3000, far.min() + 1)]].tolist()))
    return ids


def main_road_near(city_id: str, lat: float, lon: float) -> int | None:
    net = network(city_id)
    far = np.where((net.kind < MAIN) & (net.name > 0), net.near(lat, lon), np.inf)
    i = int(far.argmin())
    return int(net.name[i]) if far[i] < 3000 else None


@lru_cache(maxsize=6)
def longest(city_id: str, most: int = 1500) -> list[str]:
    """The city's longest named roads, main roads first."""
    net = network(city_id)
    total = np.bincount(net.name, np.where(net.kind < MAIN, net.metres * 1000, net.metres), len(net.names))
    order = [i for i in np.argsort(-total) if net.names[i]]
    return [net.names[i] for i in order[:most]]


def _gates(net: Network, centre, radius: float, mine: np.ndarray, most: int = 14) -> tuple[np.ndarray, np.ndarray]:
    """Junctions where main roads cross a circle around the closure: ways in, and ways out."""
    far = _metres(net.node, *centre)
    out = []
    for inward in (True, False):
        a, b = (net.s, net.d) if inward else (net.d, net.s)
        k = np.flatnonzero((far[a] > radius) & (far[b] <= radius) & (net.kind[net.edge] < MAIN))
        k = k[np.lexsort((net.kind[net.edge[k]], ~mine[net.edge[k]]))]   # this road first, then bigger roads
        taken = []
        for x in k:
            at = net.node[a[x]]
            if all(_metres(net.node[[t]], *at)[0] > 120 for t in taken):
                taken.append(int(a[x]))
            if len(taken) == most:
                break
        out.append(np.array(taken, int))
    return out[0], out[1]


def _heading(p: np.ndarray) -> str:
    north, east = p[-1, 0] - p[0, 0], (p[-1, 1] - p[0, 1]) * np.cos(np.radians(p[0, 0]))
    if abs(north) >= abs(east):
        return "Northbound" if north > 0 else "Southbound"
    return "Eastbound" if east > 0 else "Westbound"


def close(city_id: str, road: list[int], lat: float, lon: float, length_m: float = 1000,
          everything: bool = False) -> Closure:
    """Shut about length_m of a road around a point, then compare journeys past it with the road open and shut.

    The journeys run between the main roads that cross a circle around the closure. Drivers are taken to know
    about it, so each one takes the quickest way that is left. everything: shut every road inside the circle of
    that size, as a flood might, not only the named one."""
    net = network(city_id)
    mine = np.isin(net.name, road)
    rows = np.flatnonzero(mine)
    if not len(rows):
        return Closure("", rows, problem="That road is not in the network.")
    far = net.near(lat, lon)[rows]
    centre = net.middle[rows[far.argmin()]]
    closed = rows[_metres(net.middle[rows], *centre) <= length_m / 2]
    if not len(closed):
        closed = rows[[far.argmin()]]
    if everything:
        closed = np.flatnonzero(_metres(net.middle, *centre) <= length_m / 2)
    out = Closure(net.names[net.name[rows[far.argmin()]]], closed, shapes=[net.shape(e) for e in closed])
    shut = np.zeros(len(net.a), bool)
    shut[closed] = True
    radius = max(2000.0, 1.5 * length_m)
    away = np.flatnonzero(net.near(*centre) > 5 * radius)   # too far to matter, and leaving them out is quicker
    normal, around = net.graph(away), net.graph(np.r_[away, closed])
    ins, outs = _gates(net, centre, radius, mine)
    if not len(ins) or not len(outs):
        out.problem = "No main road crosses this area, so there is no through traffic to compare."
        return out
    usual, detour = (dijkstra(g[0], indices=ins, return_predecessors=True) for g in (normal, around))
    found = []
    for i, u in enumerate(ins):
        for d in outs:
            if u == d or not np.isfinite(usual[0][i][d]):
                continue
            out.tested += 1
            lost = detour[0][i][d] - usual[0][i][d]
            if lost > 1:
                found.append((i, int(u), int(d), float(lost)))
    out.lost = [f[3] for f in found if np.isfinite(f[3])]
    out.cut = sum(not np.isfinite(f[3]) for f in found)
    if not found:
        out.problem = "Every journey tested has another way that is just as quick, so this closure adds no time."
        return out
    # Draw one journey each way: the one that uses most of the shut stretch.
    ranked = []
    for i, u, d, lost in found:
        r = net.route(normal, u, d, (usual[0][i], usual[1][i]))
        ranked.append((float(net.metres[r.edges[shut[r.edges]]].sum()), i, u, d, r))
    ranked.sort(key=lambda x: (-round(x[0], -2), x[4].seconds))
    for on, i, u, d, before in ranked:
        way = net.node[d] - net.node[u]
        if len(out.ways) == 2 or (out.ways and np.dot(way, first) >= 0):
            continue
        first = way
        out.ways.append(Way(_heading(before.path), on, before, net.route(around, u, d, (detour[0][i], detour[1][i]))))
    return out


def trip(city_id: str, closure: Closure | None, start: tuple[float, float], end: tuple[float, float]) -> tuple[Route | None, Route | None]:
    """A chosen journey with every road open and with the closure."""
    net = network(city_id)
    s, e = net.nearest_node(*start), net.nearest_node(*end)
    if s == e:
        return None, None
    before = net.route(net.graph(), s, e)
    return before, net.route(net.graph(closure.closed), s, e) if closure is not None else None


def another(city_id: str, best: Route, start: tuple[float, float], end: tuple[float, float]) -> Route | None:
    """A second way that is mostly different and at most half as long again, or None."""
    net = network(city_id)
    m, pick = net.graph()
    used = np.isin(net.edge, best.edges)
    m = m.copy()
    n, rows = len(net.node), np.repeat(np.arange(len(net.node)), np.diff(m.indptr))
    pairs = rows.astype(np.int64) * n + m.indices
    m.data[np.isin(pairs, net.s[used].astype(np.int64) * n + net.d[used])] *= 1.6
    r = net.route((m, pick), net.nearest_node(*start), net.nearest_node(*end))
    r.seconds = float(net.seconds[r.edges].sum())
    shared = net.metres[r.edges[np.isin(r.edges, best.edges)]].sum()
    return r if shared < 0.6 * r.metres and r.seconds < 1.5 * best.seconds else None


def steps(route: Route, short: float = 60) -> list[tuple[str, float]]:
    """Road names to follow, without tiny links."""
    out = []
    for name, metres in route.via:
        if metres < short:
            continue
        name = name or "Unnamed road"
        if out and out[-1][0] == name:
            out[-1] = (name, out[-1][1] + metres)
        else:
            out.append((name, metres))
    return out


@dataclass
class Asked:
    road: str = ""
    place: str = ""
    start: str = ""
    end: str = ""
    city: str | None = None
    metres: float | None = None
    everything: bool = False


def read(text: str) -> Asked:
    """"close Outer Ring Road near Bellandur for 2 km", "MG Road blocked, from Majestic to Indiranagar"."""
    from nexora.typed import CITIES
    s, out = " ".join(text.split())[:200], Asked()
    for name in sorted(CITIES, key=len, reverse=True):
        # "Old Madras Road" is a road, not the city of Chennai.
        if re.search(rf"\b{name}\b(?!\s+(?:road|rd|highway|street|expressway|high road))", s, re.I):
            out.city = CITIES[name]
            s = re.sub(rf"[\s,]*\b(?:in\s+)?{name}\b(?!\s+(?:road|rd|highway|street|expressway|high road))", "", s, flags=re.I)
            break
    m = re.search(r"(\d+(?:\.\d+)?)\s*(km|kms|kilomet(?:re|er)s?|m|met(?:re|er)s?)\b", s, re.I)
    if m:
        out.metres = float(m[1]) * (1000 if m[2].lower().startswith("k") else 1)
        s = re.sub(r"\b(?:for|over|about|within)?\s*" + re.escape(m[0]), "", s, flags=re.I)
    out.everything = bool(re.search(r"\b(flood\w*|all roads|every road|whole area)\b", s, re.I))
    m = re.search(r"\bfrom\s+(.+?)\s+to\s+(.+?)(?=\s+(?:if|when|with)\b|[,.;?!]|$)", s, re.I)
    if m:
        out.start, out.end = m[1].strip(), m[2].strip()
        s = s.replace(m[0], " ")
    if not out.start and not re.search(r"\b(clos\w*|shut\w*|block\w*|flood\w*|accident)\b", s, re.I):
        m = re.fullmatch(r"(?:(?:show|find|give|get|me|the|best|way|route|directions?|how|do|can|i|to go|go|travel|drive|trip)\s+)*(.+?)\s+to\s+(.+?)[?!.]*", s, re.I)
        if m:
            out.start, out.end, s = m[1].strip(), m[2].strip(), ""
    s = re.sub(r"\b(what if|if|when|please|can you|closed?|closes|closing|closure|shut|shuts|shutting|block(?:ed|s)?|blocking|"
               r"is|are|was|gets?|due to|because of|flood(?:ed|ing|s)?|all roads|every road|whole area|accident|repairs?|the|of|road work|roadwork|trip|route|going|go|goes|travel|drive|detour|show|find|give|get|me|best|way|directions?|how|do|can|i)\b",
               " ", s, flags=re.I)
    s = re.sub(r"[?!.;]|^\s*to\b|\bto\s*[?!.;]*\s*$", " ", s, flags=re.I)
    parts = re.split(r"\b(?:near|at|around|in|beside|opposite|by)\b|,", s, maxsplit=1, flags=re.I)
    out.road = " ".join(parts[0].split())
    out.place = " ".join(parts[1].replace(",", " ").split()) if len(parts) > 1 else ""
    return out
