from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from slot_analyzer.browser.pscube_browser import PscubeBrowser, _console_print
from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord, parse_m06_detail
from slot_analyzer.scrapers.ptown import PtownScraper


class PtownDetailScraper:
    """Playwright 経由で台詳細（m06）を取得する。"""

    def __init__(
        self,
        config: AppConfig,
        shop: ShopConfig,
        *,
        profile_dir: Path | None = None,
        headless: bool = False,
        workers: int = 1,
    ) -> None:
        if shop.ptown is None:
            raise ValueError(f"Shop {shop.key} has no ptown configuration")
        self._config = config
        self._shop = shop
        self._ptown = shop.ptown
        self._profile_dir = profile_dir or playwright_profile_dir()
        self._headless = headless
        self._workers = max(1, workers)
        self._index_scraper = PtownScraper(config, shop)

    def list_table_numbers(self) -> list[str]:
        """スロット台番号のみ（cd_ps=2、低貸し除外）。"""
        models = self._index_scraper.fetch_machine_models()
        numbers: list[str] = []
        seen: set[str] = set()
        for model in models:
            for cd_dai in model.table_numbers:
                if cd_dai in seen:
                    continue
                seen.add(cd_dai)
                numbers.append(cd_dai)
        return numbers

    def fetch_detail_records(
        self,
        *,
        table_numbers: list[str] | None = None,
        max_tables: int | None = None,
        on_table: Callable[[list[MachineDetailRecord]], None] | None = None,
    ) -> list[MachineDetailRecord]:
        table_numbers = table_numbers or self.list_table_numbers()
        if max_tables is not None:
            table_numbers = table_numbers[:max_tables]

        if self._workers <= 1:
            return self._fetch_detail_records_sequential(
                table_numbers,
                on_table=on_table,
            )
        return self._fetch_detail_records_parallel(
            table_numbers,
            on_table=on_table,
        )

    def _fetch_detail_records_sequential(
        self,
        table_numbers: list[str],
        *,
        on_table: Callable[[list[MachineDetailRecord]], None] | None,
    ) -> list[MachineDetailRecord]:
        import time

        records: list[MachineDetailRecord] = []
        total = len(table_numbers)
        index = 0
        consecutive_closed = 0
        max_consecutive_closed = 5
        same_dai_retries: dict[str, int] = {}
        max_same_dai_retries = 4

        while index < total:
            try:
                with PscubeBrowser(
                    pscube_uid=self._ptown.pscube_uid,
                    referer=self._ptown.shop_url,
                    profile_dir=self._profile_dir,
                    config=self._config.scraping,
                    headless=self._headless,
                ) as browser:
                    consecutive_closed = 0
                    while index < total:
                        cd_dai = table_numbers[index]
                        index += 1
                        try:
                            day_records = self._parse_payload(browser.fetch_m06_payload(cd_dai))
                        except Exception as exc:
                            message = str(exc)
                            _console_print(
                                f"[{index}/{total}] dai={cd_dai} ERROR: {exc}"
                            )
                            if "has been closed" in message or "TargetClosed" in message:
                                retries = same_dai_retries.get(cd_dai, 0) + 1
                                same_dai_retries[cd_dai] = retries
                                consecutive_closed += 1
                                if retries <= max_same_dai_retries:
                                    index -= 1
                                else:
                                    _console_print(
                                        f"[{index}/{total}] dai={cd_dai} skip after "
                                        f"{retries} browser-closed failures"
                                    )
                                break
                            # m06 取りこぼしも同台リトライ（CF一時失敗）
                            retries = same_dai_retries.get(cd_dai, 0) + 1
                            same_dai_retries[cd_dai] = retries
                            if retries <= 2:
                                index -= 1
                                time.sleep(2 * retries)
                            continue
                        same_dai_retries.pop(cd_dai, None)
                        records.extend(day_records)
                        if on_table and day_records:
                            on_table(day_records)
                        machine_name = day_records[0].machine_name if day_records else "?"
                        _console_print(
                            f"[{index}/{total}] dai={cd_dai} {machine_name} "
                            f"days={len(day_records)}"
                        )
            except Exception as exc:
                message = str(exc)
                _console_print(f"Browser session error: {exc}")
                consecutive_closed += 1
                if consecutive_closed >= max_consecutive_closed:
                    raise RuntimeError(
                        f"Chrome relaunch failed {consecutive_closed} times in a row: {exc}"
                    ) from exc
                if "has been closed" not in message and "TargetClosed" not in message:
                    # launch/profile failure — still retry with backoff
                    pass
                time.sleep(min(15, 2 * consecutive_closed))
                continue

            if consecutive_closed > 0 and index < total:
                time.sleep(min(10, 2 * consecutive_closed))

        records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
        return records

    def _fetch_detail_records_parallel(
        self,
        table_numbers: list[str],
        *,
        on_table: Callable[[list[MachineDetailRecord]], None] | None,
    ) -> list[MachineDetailRecord]:
        records: list[MachineDetailRecord] = []
        browser = PscubeBrowser(
            pscube_uid=self._ptown.pscube_uid,
            referer=self._ptown.shop_url,
            profile_dir=self._profile_dir,
            config=self._config.scraping,
            headless=self._headless,
        )

        def handle_payload(cd_dai: str, payload: dict) -> None:
            day_records = self._parse_payload(payload)
            records.extend(day_records)
            if on_table and day_records:
                on_table(day_records)

        print(f"並列取得: workers={self._workers}", flush=True)
        browser.fetch_m06_payloads_parallel(
            table_numbers,
            workers=self._workers,
            on_payload=handle_payload,
        )

        records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
        return records

    def _parse_payload(self, payload: dict) -> list[MachineDetailRecord]:
        return parse_m06_detail(
            payload,
            shop_key=self._shop.key,
            allowed_bai=self._ptown.allowed_bai,
        )
