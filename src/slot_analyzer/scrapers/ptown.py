from __future__ import annotations

from slot_analyzer.config import AppConfig, ShopConfig
from slot_analyzer.parsers.ptown_parser import MachineDailyRecord, MachineModel, parse_machine_daily, parse_machine_index
from slot_analyzer.pscube_client import CurlCffiClient, build_machine_page_urls, build_pscube_urls


class PtownScraper:
    """ぱちタウン（P's Cube）から台別データを取得する。"""

    def __init__(self, config: AppConfig, shop: ShopConfig) -> None:
        if shop.ptown is None:
            raise ValueError(f"Shop {shop.key} has no ptown configuration")
        if not shop.ptown.has_machine_data:
            raise ValueError(
                f"Shop {shop.key} has no pscube_uid; machine data is unavailable on P-town web"
            )
        self._config = config
        self._shop = shop
        self._ptown = shop.ptown
        self._urls = build_pscube_urls(self._ptown.pscube_uid)  # type: ignore[arg-type]
        self._client = CurlCffiClient(
            config.scraping,
            warmup_urls=(self._ptown.shop_url, self._urls["root"]),
        )

    def fetch_machine_models(self) -> list[MachineModel]:
        headers = {
            "Referer": self._ptown.shop_url,
            "X-Requested-With": "XMLHttpRequest",
        }
        response = self._client.get(self._urls["machine_index"], headers=headers)
        models = parse_machine_index(response.json())
        return self._filter_models(models)

    def _filter_models(self, models: list[MachineModel]) -> list[MachineModel]:
        allowed = set(self._ptown.allowed_bai)
        return [model for model in models if model.bai in allowed]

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

        records: list[MachineDailyRecord] = []
        for model in models:
            view_url, data_url = build_machine_page_urls(
                self._ptown.pscube_uid,
                machine_name=model.machine_name,
                bai=model.bai,
            )
            self._client.get(
                view_url,
                headers={"Referer": self._ptown.shop_url},
            )
            response = self._client.get(
                data_url,
                headers={
                    "Referer": view_url,
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            records.extend(
                parse_machine_daily(
                    response.json(),
                    shop_key=self._shop.key,
                    machine_name=model.machine_name,
                    bai=model.bai,
                    cd_kisyu=model.cd_kisyu,
                    day_offsets=day_offsets,
                )
            )

        records.sort(key=lambda item: (item.business_date, item.cd_dai), reverse=True)
        return records
