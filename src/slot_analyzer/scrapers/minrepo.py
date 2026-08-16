from __future__ import annotations

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.http_client import RateLimitedClient
from slot_analyzer.parsers.minrepo_parser import (
    DailySummary,
    find_last_page_number,
    iter_page_urls,
    parse_tag_page,
)


class MinRepoScraper:
    """みんレポの店舗タグページから日次サマリーを取得する。"""

    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        self._config = config
        self._shop = shop
        self._client = RateLimitedClient(config.scraping)

    def fetch_daily_summaries(
        self,
        *,
        max_pages: int | None = None,
        default_year: int | None = None,
    ) -> list[DailySummary]:
        year = default_year or self._config.default_year
        first_html = self._client.get(self._shop.minrepo_tag_url).text
        last_page = find_last_page_number(first_html)
        if max_pages is not None:
            last_page = min(last_page, max_pages)

        summaries: list[DailySummary] = []
        seen_urls: set[str] = set()

        for page_url in iter_page_urls(self._shop.minrepo_tag_url, last_page):
            html = first_html if page_url.endswith(self._normalized_tag_url()) else self._client.get(page_url).text
            page_summaries = parse_tag_page(
                html,
                shop_key=self._shop.key,
                page_url=page_url,
                default_year=year,
            )
            for summary in page_summaries:
                if summary.detail_url in seen_urls:
                    continue
                seen_urls.add(summary.detail_url)
                summaries.append(summary)

        summaries.sort(key=lambda item: item.date, reverse=True)
        return summaries

    def _normalized_tag_url(self) -> str:
        return self._shop.minrepo_tag_url if self._shop.minrepo_tag_url.endswith("/") else f"{self._shop.minrepo_tag_url}/"
