from datetime import datetime, timezone

import pytest

from nexora import config


@pytest.fixture
def now():
    return datetime(2026, 12, 27, 9, 20, tzinfo=timezone.utc)


@pytest.fixture
def cities():
    return config.load_cities()


@pytest.fixture(autouse=True)
def safe_env(tmp_path, monkeypatch):
    """Tests never touch your real data or key."""
    monkeypatch.setenv("NEXORA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENAQ_API_KEY", "")
