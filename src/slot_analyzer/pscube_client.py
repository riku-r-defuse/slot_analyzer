from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

from curl_cffi import requests as curl_requests
from curl_cffi.requests.exceptions import HTTPError, RequestException

from slot_analyzer.config import ScrapingConfig

SLOT_CD_PS = 2
RETRYABLE_STATUS_CODES = frozenset({403, 429, 500, 502, 503, 504})
DEFAULT_IMPERSONATE = "chrome120"


class WarmupBlockedError(RuntimeError):
    """HTTP warmup が 403/429 等で拒否された（browser warm へエスカレート用）."""


class CurlCffiClient:
    """Cloudflare対策付きのレート制限HTTPクライアント。"""

    def __init__(
        self,
        config: ScrapingConfig,
        *,
        warmup_urls: tuple[str, ...] = (),
        max_retries: int = 3,
        retry_backoff_sec: float = 3.0,
        impersonate: str = DEFAULT_IMPERSONATE,
    ) -> None:
        self._config = config
        self._warmup_urls = warmup_urls
        self._max_retries = max(1, max_retries)
        self._retry_backoff_sec = retry_backoff_sec
        self._impersonate = impersonate
        self._session = curl_requests.Session(impersonate=impersonate)
        self._last_request_at: float | None = None
        self._warmed_up = False
        self._skip_http_warmup = False

    def mark_warmed_up(self) -> None:
        """browser cookie 注入後など、HTTP warmup をスキップする."""
        self._warmed_up = True
        self._skip_http_warmup = True

    def get(self, url: str, **kwargs: Any) -> curl_requests.Response:
        headers = self._merge_headers(kwargs.pop("headers", None))
        timeout = kwargs.pop("timeout", self._config.timeout_sec)
        last_error: HTTPError | None = None

        for attempt in range(self._max_retries):
            self._ensure_warmup()
            self._wait()
            try:
                response = self._session.get(url, headers=headers, timeout=timeout, **kwargs)
                response.raise_for_status()
                self._last_request_at = time.monotonic()
                return response
            except HTTPError as exc:
                last_error = exc
                status = exc.response.status_code if exc.response is not None else None
                if status not in RETRYABLE_STATUS_CODES or attempt >= self._max_retries - 1:
                    raise
                # browser cookie がある場合は HTTP warmup をやり直さない
                if not self._skip_http_warmup:
                    self._warmed_up = False
                sleep_sec = self._retry_backoff_sec * (attempt + 1)
                time.sleep(sleep_sec)
            except RequestException:
                if attempt >= self._max_retries - 1:
                    raise
                if not self._skip_http_warmup:
                    self._warmed_up = False
                time.sleep(self._retry_backoff_sec * (attempt + 1))

        if last_error is not None:
            raise last_error
        raise RuntimeError("request failed without response")

    def _ensure_warmup(self) -> None:
        if self._warmed_up or not self._warmup_urls or self._skip_http_warmup:
            return
        blocked_url: str | None = None
        blocked_status: int | None = None
        for url in self._warmup_urls:
            self._wait()
            try:
                response = self._session.get(
                    url,
                    headers=self._merge_headers(),
                    timeout=self._config.timeout_sec,
                )
                status = int(getattr(response, "status_code", 0) or 0)
                if status in (403, 429):
                    blocked_url = url
                    blocked_status = status
                    break
            except HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (403, 429):
                    blocked_url = url
                    blocked_status = status
                    break
            self._last_request_at = time.monotonic()
        if blocked_url is not None:
            # 嘘の成功にしない。呼び出し側で browser warm へ。
            raise WarmupBlockedError(
                f"HTTP warmup blocked ({blocked_status}) for {blocked_url}"
            )
        self._warmed_up = True

    def _merge_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "User-Agent": self._config.user_agent,
        }
        if extra:
            headers.update(extra)
        return headers

    def _wait(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        remaining = self._config.request_interval_sec - elapsed
        if remaining > 0:
            time.sleep(remaining)


def build_pscube_urls(pscube_uid: str) -> dict[str, str]:
    root = f"https://www.pscube.jp/dedamajyoho-P-townDMMpachi/{pscube_uid}/"
    cgi = f"{root}cgi-bin/"
    return {
        "root": root,
        "cgi": cgi,
        "machine_index": f"{cgi}nc-m03-002.php?cd_ps={SLOT_CD_PS}",
    }


def build_machine_page_urls(
    pscube_uid: str,
    *,
    machine_name: str,
    bai: float,
) -> tuple[str, str]:
    cgi = f"https://www.pscube.jp/dedamajyoho-P-townDMMpachi/{pscube_uid}/cgi-bin/"
    encoded_name = quote(machine_name)
    query = f"cd_ps={SLOT_CD_PS}&bai={bai}&nmk_kisyu={encoded_name}"
    view_url = f"{cgi}nc-v05-003.php?{query}"
    data_url = f"{cgi}nc-m05-003.php?{query}"
    return view_url, data_url
