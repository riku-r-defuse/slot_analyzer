from __future__ import annotations

from slot_analyzer.config import PapimoRateConfig
from slot_analyzer.scrapers.papimo import PapimoScraper


class _DummyScraper(PapimoScraper):
    def __init__(self, html_by_url: dict[str, str]) -> None:
        self._html_by_url = html_by_url
        self._resolved_rates = {}
        self._papimo = type("P", (), {"store_code": "00061922", "base_url": "https://papimo.jp"})()

    def _get(self, url: str) -> str:
        return self._html_by_url[url]

    def _absolute_path(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return f"https://papimo.jp{path}"


def test_resolve_rate_upgrades_stale_suffix() -> None:
    stale = "1-21.73-1504624"
    fresh = "1-21.73-1507339"
    stale_html = f"""
    <a href="/h/00061922/hit/index_machine/{stale}/">old</a>
    <a href="/h/00061922/hit/index_machine/{fresh}/">new</a>
    """
    fresh_html = f"""
    <a href="/h/00061922/hit/index_sort/226060006/{fresh}/"><p class="name">10台 L TEST</p></a>
    """
    scraper = _DummyScraper(
        {
            f"https://papimo.jp/h/00061922/hit/index_machine/{stale}/": stale_html,
            f"https://papimo.jp/h/00061922/hit/index_machine/{fresh}/": fresh_html,
        }
    )
    configured = PapimoRateConfig(
        bai=21.73,
        machine_index_path=f"/h/00061922/hit/index_machine/{stale}/",
        rate_suffix=stale,
    )
    resolved = scraper.resolve_rate(configured)
    assert resolved.rate_suffix == fresh
    assert fresh in resolved.machine_index_path
