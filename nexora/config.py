"""City list and settings. Secrets come from .env, never from code."""
import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


class City(BaseModel):
    id: str
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    airport: str = Field(pattern=r"^[A-Z]{4}$")
    airport_name: str
    timezone: str
    search_radius_km: float = Field(gt=0, le=50)


@lru_cache
def load_cities() -> tuple[City, ...]:
    raw = yaml.safe_load((ROOT / "config" / "cities.yaml").read_text(encoding="utf-8"))
    cities = tuple(City(**c) for c in raw["cities"])
    if len({c.id for c in cities}) != len(cities):
        raise ValueError("config/cities.yaml has two cities with the same id")
    return cities


def data_dir() -> Path:
    return Path(os.getenv("NEXORA_DATA_DIR") or ROOT / "data")


def data_url() -> str:
    """Where the hourly collector's history is published. Set it to nothing to
    use only the history on this computer."""
    default = "https://raw.githubusercontent.com/Guru-4747/nexora-intelligence/data"
    return os.getenv("NEXORA_DATA_URL", default).rstrip("/")


def openaq_key() -> str | None:
    return (os.getenv("OPENAQ_API_KEY") or "").strip() or None
