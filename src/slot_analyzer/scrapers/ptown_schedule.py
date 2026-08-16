from __future__ import annotations

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.parsers.ptown_schedule_parser import (
    PtownVisitEvent,
    build_ptown_schedule_urls,
    merge_visit_events,
    parse_informations_html,
    parse_schedule_html,
)
from slot_analyzer.pscube_client import CurlCffiClient


class PtownScheduleScraper:
    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        if shop.ptown is None:
            raise ValueError(f"Shop {shop.key} has no ptown configuration")
        self._shop = shop
        self._client = CurlCffiClient(config.scraping)
        self._urls = build_ptown_schedule_urls(
            shop_url=shop.ptown.shop_url,
            shop_id=shop.ptown.shop_id,
        )

    def fetch_visit_events(self) -> list[PtownVisitEvent]:
        schedule_events: list[PtownVisitEvent] = []
        try:
            schedule_html = self._client.get(self._urls["schedule"]).text
            schedule_events = parse_schedule_html(schedule_html, shop_key=self._shop.key)
        except Exception:
            pass
        information_html = self._client.get(self._urls["informations"]).text
        information_events = parse_informations_html(
            information_html,
            shop_key=self._shop.key,
        )
        return merge_visit_events([*schedule_events, *information_events])
