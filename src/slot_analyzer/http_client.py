from __future__ import annotations

import time
from typing import Any

import requests

from slot_analyzer.config import ScrapingConfig


class RateLimitedClient:
    """アクセス間隔を守るHTTPクライアント。"""

    def __init__(self, config: ScrapingConfig) -> None:
        self._config = config
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": config.user_agent})
        self._last_request_at: float | None = None

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        self._wait()
        response = self._session.get(
            url,
            timeout=kwargs.pop("timeout", self._config.timeout_sec),
            **kwargs,
        )
        response.raise_for_status()
        self._last_request_at = time.monotonic()
        return response

    def _wait(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        remaining = self._config.request_interval_sec - elapsed
        if remaining > 0:
            time.sleep(remaining)
