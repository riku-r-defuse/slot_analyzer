# -*- coding: utf-8 -*-
"""X公開プロフィールから来店告知を取得（公式APIなし・無料）。"""
from __future__ import annotations

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.parsers.ptown_schedule_parser import PtownVisitEvent
from slot_analyzer.parsers.twitter_visit_parser import parse_x_profile_html
from slot_analyzer.pscube_client import CurlCffiClient


class TwitterVisitScraper:
    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        if not shop.twitter_handle:
            raise ValueError(f"Shop {shop.key} has no twitter handle")
        self._shop = shop
        self._client = CurlCffiClient(config.scraping)

    def fetch_visit_events(self) -> list[PtownVisitEvent]:
        handle = self._shop.twitter_handle
        assert handle is not None
        url = f"https://x.com/{handle}"
        html = self._client.get(url).text
        return parse_x_profile_html(html, shop_key=self._shop.key)
