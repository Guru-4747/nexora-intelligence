"""One polite way to call an API: 10-second timeout, 3 tries, growing waits."""
import logging

import requests
from tenacity import (before_sleep_log, retry, retry_if_exception_type,
                      stop_after_attempt, wait_exponential)

log = logging.getLogger("nexora")
session = requests.Session()
session.headers["User-Agent"] = "nexora-intelligence/0.1 (+https://github.com/Guru-4747/nexora-intelligence)"


class Temporary(Exception):
    """Worth trying again: timeout, dropped connection, rate limit, server error."""


@retry(retry=retry_if_exception_type(Temporary), stop=stop_after_attempt(3),
       wait=wait_exponential(multiplier=2, min=2, max=20), reraise=True,
       before_sleep=before_sleep_log(log, logging.WARNING))
def get_json(url: str, params: dict | None = None, headers: dict | None = None, timeout: int = 10):
    try:
        r = session.get(url, params=params, headers=headers, timeout=timeout)
    except (requests.ConnectionError, requests.Timeout) as e:
        raise Temporary(f"{type(e).__name__} calling {url}") from e
    if r.status_code == 429 or r.status_code >= 500:
        raise Temporary(f"HTTP {r.status_code} from {url}")
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} from {url}: {r.text[:200]}")
    if r.status_code == 204 or not r.content:
        return []
    return r.json()
