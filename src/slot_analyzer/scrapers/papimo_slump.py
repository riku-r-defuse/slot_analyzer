from __future__ import annotations

import time
from datetime import date

from curl_cffi.requests.exceptions import HTTPError

from slot_analyzer.config import AppConfig, ScrapingConfig, ShopConfig
from slot_analyzer.parsers.papimo_slump_parser import parse_slump_png_diff
from slot_analyzer.pscube_client import CurlCffiClient

RETRYABLE_STATUS_CODES = frozenset({405, 429, 500, 502, 503, 504})


class PapimoSlumpScraper:
    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        if shop.papimo is None:
            raise ValueError(f"Shop {shop.key} has no papimo configuration")
        self._shop = shop
        self._papimo = shop.papimo
        slump_config = ScrapingConfig(
            request_interval_sec=max(config.scraping.request_interval_sec, 4.0),
            timeout_sec=config.scraping.timeout_sec,
            user_agent=config.scraping.user_agent,
        )
        self._client = CurlCffiClient(
            slump_config,
            max_retries=5,
            retry_backoff_sec=8.0,
        )

    def fetch_diff_coins(
        self,
        *,
        cd_dai: str,
        cd_kisyu: str,
        business_date: date,
    ) -> int | None:
        url = self._slump_url(cd_dai=cd_dai, cd_kisyu=cd_kisyu, business_date=business_date)
        referer = f"{self._papimo.base_url}/h/{self._papimo.store_code}/hit/view/{cd_dai}"
        last_error: HTTPError | None = None
        for attempt in range(5):
            try:
                response = self._client.get(url, headers={"Referer": referer})
                return parse_slump_png_diff(response.content)
            except HTTPError as exc:
                last_error = exc
                status = exc.response.status_code if exc.response is not None else None
                if status not in RETRYABLE_STATUS_CODES or attempt >= 4:
                    raise
                time.sleep(8.0 * (attempt + 1))
        if last_error is not None:
            raise last_error
        return None

    def _slump_url(self, *, cd_dai: str, cd_kisyu: str, business_date: date) -> str:
        path = (
            f"/h/slp/{self._papimo.store_code}/{cd_dai}/{cd_kisyu}/"
            f"{business_date.strftime('%Y%m%d')}/43/0/18.png"
        )
        return f"{self._papimo.base_url}{path}"
