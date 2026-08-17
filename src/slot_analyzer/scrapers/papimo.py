from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta

from slot_analyzer.config import AppConfig, PapimoConfig, PapimoRateConfig, ShopConfig
from slot_analyzer.parsers.papimo_parser import (
    RECENT_DAY_DEPTH,
    parse_dai_daily_record_for_date,
    parse_dai_detail_record_for_date,
    parse_dai_detail_records,
    parse_machine_index_entries,
    parse_max_pages,
    parse_reference_date,
    parse_sort_daily_records,
    parse_sort_stat_daily_records,
)
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord
from slot_analyzer.parsers.ptown_parser import MachineDailyRecord, MachineModel
from slot_analyzer.pscube_client import CurlCffiClient

INDEX_MACHINE_PATH_RE = re.compile(r"/hit/index_machine/([^/\"']+)/?")


class PapimoScraper:
    """PAPIMO 公開データを既存の台別スキーマへ取り込む。"""

    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        if shop.papimo is None:
            raise ValueError(f"Shop {shop.key} has no papimo configuration")
        self._config = config
        self._shop = shop
        self._papimo = shop.papimo
        self._client = CurlCffiClient(config.scraping)
        self._resolved_rates: dict[str, PapimoRateConfig] = {}

    def fetch_machine_models(self) -> list[MachineModel]:
        models: list[MachineModel] = []
        for configured in self._papimo.rates:
            rate = self.resolve_rate(configured)
            for html in self._iter_machine_index_pages(rate):
                for entry in parse_machine_index_entries(html, rate_suffix=rate.rate_suffix):
                    sort_html = self._get(self._sort_url(entry.machine_id, rate.rate_suffix))
                    reference_date = parse_reference_date(sort_html)
                    day_records = parse_sort_daily_records(
                        sort_html,
                        shop_key=self._shop.key,
                        machine_name=entry.machine_name,
                        cd_kisyu=entry.machine_id,
                        bai=rate.bai,
                        reference_date=reference_date,
                        day_offsets=(0,),
                    )
                    if not day_records:
                        day_records = parse_sort_stat_daily_records(
                            sort_html,
                            shop_key=self._shop.key,
                            machine_name=entry.machine_name,
                            cd_kisyu=entry.machine_id,
                            bai=rate.bai,
                            business_date=reference_date,
                        )
                    table_numbers = tuple(record.cd_dai for record in day_records)
                    models.append(
                        MachineModel(
                            machine_name=entry.machine_name,
                            cd_kisyu=entry.machine_id,
                            bai=rate.bai,
                            table_numbers=table_numbers,
                        )
                    )
        return models

    def resolve_rate(self, rate: PapimoRateConfig) -> PapimoRateConfig:
        """設定の rate_suffix が古くても、現行の index_machine ID を解決する。"""
        cached = self._resolved_rates.get(rate.rate_suffix)
        if cached is not None:
            return cached

        first_html = self._get(self._absolute_path(rate.machine_index_path))
        if parse_machine_index_entries(first_html, rate_suffix=rate.rate_suffix):
            self._resolved_rates[rate.rate_suffix] = rate
            return rate

        candidates = self._discover_rate_suffixes(first_html, preferred=rate.rate_suffix)
        for suffix in candidates:
            path = f"/h/{self._papimo.store_code}/hit/index_machine/{suffix}/"
            html = first_html if suffix == rate.rate_suffix else self._get(self._absolute_path(path))
            if parse_machine_index_entries(html, rate_suffix=suffix):
                resolved = PapimoRateConfig(
                    bai=rate.bai,
                    machine_index_path=path,
                    rate_suffix=suffix,
                )
                print(
                    f"[papimo] rate_suffix updated: {rate.rate_suffix} -> {suffix}",
                    flush=True,
                )
                self._resolved_rates[rate.rate_suffix] = resolved
                return resolved

        self._resolved_rates[rate.rate_suffix] = rate
        return rate

    def _discover_rate_suffixes(self, html: str, *, preferred: str) -> list[str]:
        found = list(dict.fromkeys(INDEX_MACHINE_PATH_RE.findall(html)))
        if not found:
            return [preferred]

        preferred_stem = preferred.rsplit("-", 1)[0]  # e.g. 1-21.73
        ranked: list[tuple[int, str]] = []
        for suffix in found:
            score = 0
            if suffix == preferred:
                score += 100
            if suffix.rsplit("-", 1)[0] == preferred_stem:
                score += 50
            # Prefer higher trailing IDs (newer hall catalogs).
            tail = suffix.rsplit("-", 1)[-1]
            if tail.isdigit():
                score += min(int(tail) % 100000, 49)
            ranked.append((score, suffix))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [suffix for _, suffix in ranked]

    def fetch_machine_daily_records(
        self,
        *,
        models: list[MachineModel] | None = None,
        max_machines: int | None = None,
        day_offsets: tuple[int, ...] | None = None,
    ) -> list[MachineDailyRecord]:
        models = models or self.fetch_machine_models()
        if max_machines is not None:
            models = models[:max_machines]

        offsets = day_offsets if day_offsets is not None else tuple(range(self._papimo.day_depth))
        recent_offsets, historical_offsets = self._split_offsets(offsets)
        records: list[MachineDailyRecord] = []
        rate_by_bai = {
            configured.bai: self.resolve_rate(configured)
            for configured in self._papimo.rates
        }
        reference_date: date | None = None
        used_stat_tabs = False

        for model in models:
            rate = rate_by_bai.get(model.bai)
            if rate is None:
                continue
            if recent_offsets:
                html = self._get(self._sort_url(model.cd_kisyu, rate.rate_suffix))
                reference_date = parse_reference_date(html, fallback=reference_date)
                recent_records = parse_sort_daily_records(
                    html,
                    shop_key=self._shop.key,
                    machine_name=model.machine_name,
                    cd_kisyu=model.cd_kisyu,
                    bai=model.bai,
                    reference_date=reference_date,
                    day_offsets=recent_offsets,
                )
                # sort-data が無い店は日付タブURLで取る（持ちメダル込み、最大4日前まで）
                if not recent_records:
                    used_stat_tabs = True
                    tab_offsets = tuple(o for o in offsets if 0 <= o <= 4)
                    for offset in tab_offsets:
                        day_html = self._get(
                            self._sort_url(
                                model.cd_kisyu,
                                rate.rate_suffix,
                                date_type=offset + 1,
                            )
                        )
                        recent_records.extend(
                            parse_sort_stat_daily_records(
                                day_html,
                                shop_key=self._shop.key,
                                machine_name=model.machine_name,
                                cd_kisyu=model.cd_kisyu,
                                bai=model.bai,
                                business_date=reference_date - timedelta(days=offset),
                            )
                        )
                records.extend(recent_records)

        if historical_offsets:
            if used_stat_tabs:
                historical_offsets = tuple(o for o in historical_offsets if o > 4)
            if historical_offsets:
                reference_date = reference_date or date.today()
                dai_lookup = self._build_dai_lookup(models)
                for cd_dai, model in sorted(dai_lookup.items(), key=lambda item: int(item[0])):
                    for offset in historical_offsets:
                        business_date = reference_date - timedelta(days=offset)
                        html = self._get(self._view_url(cd_dai, business_date))
                        record = parse_dai_daily_record_for_date(
                            html,
                            shop_key=self._shop.key,
                            cd_dai=cd_dai,
                            bai=model.bai,
                            business_date=business_date,
                            machine_name=model.machine_name,
                            cd_kisyu=model.cd_kisyu,
                        )
                        if record is not None:
                            records.append(record)

        records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
        return records

    def list_table_numbers(self) -> list[str]:
        numbers: list[str] = []
        seen: set[str] = set()
        for model in self.fetch_machine_models():
            for cd_dai in model.table_numbers:
                if cd_dai not in seen:
                    seen.add(cd_dai)
                    numbers.append(cd_dai)
        numbers.sort(key=int)
        return numbers

    def fetch_detail_records(
        self,
        *,
        table_numbers: list[str],
        on_table: Callable[[list[MachineDetailRecord]], None] | None = None,
        day_offsets: tuple[int, ...] | None = None,
    ) -> list[MachineDetailRecord]:
        # 日付付き view URL を必ず使う。
        # 日付なしページの「本日/1日前/2日前」は、サイト日付ロール前だと
        # 「本日」が空のまま隣の行に当日確定値が載り、日付が1日ずれて保存されるため。
        offsets = day_offsets if day_offsets is not None else tuple(range(self._papimo.day_depth))
        default_bai = self._papimo.rates[0].bai if self._papimo.rates else 21.73
        records: list[MachineDetailRecord] = []
        reference_date: date | None = None

        for cd_dai in table_numbers:
            try:
                if reference_date is None:
                    anchor_html = self._get(self._view_url(cd_dai))
                    reference_date = parse_reference_date(
                        anchor_html, fallback=date.today()
                    )

                table_records: list[MachineDetailRecord] = []
                for offset in offsets:
                    business_date = reference_date - timedelta(days=offset)
                    html = self._get(self._view_url(cd_dai, business_date))
                    record = parse_dai_detail_record_for_date(
                        html,
                        shop_key=self._shop.key,
                        cd_dai=cd_dai,
                        bai=default_bai,
                        business_date=business_date,
                    )
                    if record is not None and (
                        record.total_g is not None
                        or record.bb_count is not None
                        or record.reg_count is not None
                    ):
                        table_records.append(record)

                records.extend(table_records)
                if on_table is not None and table_records:
                    on_table(table_records)
            except Exception as exc:
                print(f"  dai={cd_dai} ERROR {exc} (continue)", flush=True)
                continue

        records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
        return records

    @staticmethod
    def _split_offsets(offsets: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
        recent = tuple(offset for offset in offsets if offset < RECENT_DAY_DEPTH)
        historical = tuple(offset for offset in offsets if offset >= RECENT_DAY_DEPTH)
        return recent, historical

    @staticmethod
    def _build_dai_lookup(models: list[MachineModel]) -> dict[str, MachineModel]:
        lookup: dict[str, MachineModel] = {}
        for model in models:
            for cd_dai in model.table_numbers:
                lookup[cd_dai] = model
        return lookup

    def _iter_machine_index_pages(self, rate: PapimoRateConfig) -> list[str]:
        rate = self.resolve_rate(rate)
        first = self._get(self._absolute_path(rate.machine_index_path))
        pages = [first]
        max_pages = parse_max_pages(first)
        if max_pages <= 1:
            return pages

        pagination_path = rate.machine_index_path.replace("/index_machine/", "/index-machine/")
        for page in range(2, max_pages + 1):
            pages.append(self._get(f"{self._absolute_path(pagination_path)}?page={page}"))
        return pages

    def _sort_url(
        self,
        machine_id: str,
        rate_suffix: str,
        *,
        date_type: int | None = None,
        sort_type: int = 83,
    ) -> str:
        path = f"/h/{self._papimo.store_code}/hit/index_sort/{machine_id}/{rate_suffix}/"
        if date_type is not None:
            # date_type: 1=当日, 2=1日前, 3=2日前 ...
            path += f"{sort_type}/{date_type}/0/0"
        return self._absolute_path(path)

    def _view_url(self, cd_dai: str, business_date: date | None = None) -> str:
        path = f"/h/{self._papimo.store_code}/hit/view/{cd_dai}"
        if business_date is not None:
            path += f"/{business_date.strftime('%Y%m%d')}"
        return self._absolute_path(path)

    def _absolute_path(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return f"{self._papimo.base_url}{path}"

    def _get(self, url: str) -> str:
        return self._client.get(url).text
