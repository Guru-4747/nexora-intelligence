from datetime import datetime, timezone

import pytest
import requests

from nexora import config, http, live


@pytest.fixture
def now():
    return datetime(2026, 12, 27, 9, 20, tzinfo=timezone.utc)


@pytest.fixture
def cities():
    return config.load_cities()


@pytest.fixture(autouse=True)
def safe_env(tmp_path, monkeypatch):
    """Tests never touch the internet, your real data or your key."""
    monkeypatch.setenv("NEXORA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENAQ_API_KEY", "")
    monkeypatch.setenv("NEXORA_DATA_URL", "https://history.test")
    monkeypatch.setattr(http.get_json.retry, "sleep", lambda s: None)

    def offline(*a, **k):
        raise requests.ConnectionError("tests are offline")
    monkeypatch.setattr(http.session, "get", offline)
    live.reset()
