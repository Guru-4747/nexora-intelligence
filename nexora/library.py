"""Published advice in our own words, and a small search over it (BM25)."""
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import yaml

from nexora import scenario
from nexora.config import ROOT

TOPIC = {"rain": "flood", "heat": "heat", "pollution": "air"}   # Scenario Lab kinds
SMALL = set("a an and are as at be by can do does for from get go how i if in is it me my of on or should so that the there this to we what "
            "safe safely ok okay when where which who will with you your".split())
SAME = {"waterlog": "flood", "inundat": "flood", "aqi": "pollution", "smog": "pollution", "pollut": "pollution", "kid": "children",
        "child": "children", "baby": "children", "elder": "older", "old": "older", "senior": "older", "car": "vehicle", "current": "power",
        "electricity": "power", "electric": "power", "thunder": "lightning", "hot": "heat", "jog": "exercise", "run": "exercise", "asthma": "lung", "breath": "breathlessness",
        "drive": "vehicle", "food": "eat"}
ORDER = ["What it means", "Stage 1", "Stage 2", "Stage 3", "Stage 4", "Before", "During", "On bad days", "After", "Looking after others", "If you feel unwell"]


@dataclass(frozen=True)
class Passage:
    topic: str
    when: str
    say: str
    source: str
    url: str
    cities: tuple = ()


@lru_cache
def _file() -> dict:
    return yaml.safe_load((ROOT / "config/guidance.yaml").read_text(encoding="utf-8"))


@lru_cache
def passages() -> tuple[Passage, ...]:
    out = []
    for d in _file()["documents"].values():
        for p in d["passages"]:
            page = f", page {p['page']}" if "page" in p else ""
            out.append(Passage(p.get("topic", d["topic"]), p["when"], p["say"], d["name"] + page, d["url"], tuple(d.get("cities", ()))))
    for kind, topic in TOPIC.items():
        s = scenario.settings()[kind]
        for when, steps in s["advice"].items():
            out += [Passage(topic, when, step, s["sources"][0]["name"], s["sources"][0]["url"]) for step in steps]
    return tuple(out)


def documents() -> int:
    return len({p.url for p in passages()})


def _words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in SMALL:
            continue
        w = re.sub(r"(?:ging|ing|ed|es|s)$", "", w) if len(w) > 4 else w
        out.append(SAME.get(w, w))
    return out


@lru_cache
def _index():
    bags = [Counter(_words(f"{p.topic} {p.when} {p.say}")) for p in passages()]
    found_in = Counter(w for b in bags for w in b)
    return bags, found_in, sum(sum(b.values()) for b in bags) / len(bags)


def search(text: str, topic: str = "", city: str = "", most: int = 5) -> list[Passage]:
    """The passages that fit best. topic keeps to one subject. Advice for another city is left out."""
    bags, found_in, usual = _index()
    n, asked, scored = len(bags), set(_words(text)), []
    for i, (p, bag) in enumerate(zip(passages(), bags)):
        if (topic and p.topic != topic) or (p.cities and city not in p.cities):
            continue
        length, score = sum(bag.values()), 0.0
        for w in asked & set(bag):
            rare = math.log(1 + (n - found_in[w] + 0.5) / (found_in[w] + 0.5))
            score += rare * bag[w] * 2.5 / (bag[w] + 1.5 * (0.25 + 0.75 * length / usual))
        if score > 0 or topic:
            scored.append((-score, i, p))
    scored.sort()
    enough, kept = -0.45 * scored[0][0] if scored else 0, []
    for score, _, p in scored:
        same = any(len(set(_words(p.say)) & set(_words(k.say))) >= 0.5 * min(len(set(_words(p.say))), len(set(_words(k.say)))) for k in kept)
        if -score >= enough and not same:
            kept.append(p)
        if len(kept) == most:
            break
    return sorted(kept, key=lambda p: ORDER.index(p.when))


def helplines(city: str) -> list[dict]:
    h = _file()["helplines"]
    return [*h["all"], *h[city]]


def checked() -> str:
    return f"{_file()['checked'].day} {_file()['checked']:%B %Y}"
