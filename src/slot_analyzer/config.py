from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


@dataclass(frozen=True)
class ScrapingConfig:
    request_interval_sec: float
    timeout_sec: int
    user_agent: str


@dataclass(frozen=True)
class StorageConfig:
    data_dir: Path
    sqlite_path: Path
    csv_dir: Path


@dataclass(frozen=True)
class PapimoRateConfig:
    bai: float
    machine_index_path: str
    rate_suffix: str


@dataclass(frozen=True)
class PapimoConfig:
    store_code: str
    base_url: str = "https://papimo.jp"
    day_depth: int = 3
    rates: tuple[PapimoRateConfig, ...] = ()


@dataclass(frozen=True)
class PtownConfig:
    shop_url: str
    shop_id: int
    pscube_uid: str | None = None
    allowed_bai: tuple[float, ...] = (21.7,)

    @property
    def has_machine_data(self) -> bool:
        return self.pscube_uid is not None


@dataclass(frozen=True)
class ShopConfig:
    key: str
    name: str
    prefecture: str
    slot_count: int
    event_days: list[int]
    minrepo_tag_url: str
    minrepo_tag_slug: str
    ptown: PtownConfig | None = None
    papimo: PapimoConfig | None = None
    twitter_handle: str | None = None

    @property
    def machine_data_backend(self) -> str | None:
        if self.ptown is not None and self.ptown.has_machine_data:
            return "ptown"
        if self.papimo is not None:
            return "papimo"
        return None

    @property
    def has_visit_source(self) -> bool:
        return self.ptown is not None or bool(self.twitter_handle)


@dataclass(frozen=True)
class AppConfig:
    scraping: ScrapingConfig
    storage: StorageConfig
    default_year: int
    shops: dict[str, ShopConfig]


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_shop_rollout(path: Path | None = None) -> dict[str, list[str]]:
    """日次取得・次キュー・設置改善の店舗キー一覧を読む。"""
    raw = _load_yaml(path or CONFIG_DIR / "shop_rollout.yaml")
    return {
        "daily_fetch": [str(x) for x in (raw.get("daily_fetch") or [])],
        "next_machine_data": [str(x) for x in (raw.get("next_machine_data") or [])],
        "setting_improve": [str(x) for x in (raw.get("setting_improve") or [])],
        "setting_improve_candidates": [
            str(x) for x in (raw.get("setting_improve_candidates") or [])
        ],
    }


def load_config(
    settings_path: Path | None = None,
    shops_path: Path | None = None,
) -> AppConfig:
    settings = _load_yaml(settings_path or CONFIG_DIR / "settings.yaml")
    shops_data = _load_yaml(shops_path or CONFIG_DIR / "shops.yaml")

    scraping_raw = settings.get("scraping", {})
    storage_raw = settings.get("storage", {})
    analysis_raw = settings.get("analysis", {})

    scraping = ScrapingConfig(
        request_interval_sec=float(scraping_raw.get("request_interval_sec", 1.5)),
        timeout_sec=int(scraping_raw.get("timeout_sec", 30)),
        user_agent=str(scraping_raw.get("user_agent", "slot_analyzer/0.1")),
    )

    data_dir = PROJECT_ROOT / storage_raw.get("data_dir", "data")
    storage = StorageConfig(
        data_dir=data_dir,
        sqlite_path=PROJECT_ROOT / storage_raw.get("sqlite_path", "data/slot_analyzer.db"),
        csv_dir=PROJECT_ROOT / storage_raw.get("csv_dir", "data/csv"),
    )

    shops: dict[str, ShopConfig] = {}
    for key, shop in (shops_data.get("shops") or {}).items():
        sources = shop.get("sources", {})
        minrepo = sources.get("minrepo", {})
        ptown_raw = sources.get("ptown")
        ptown = None
        if ptown_raw:
            allowed_bai_raw = ptown_raw.get("allowed_bai")
            allowed_bai = (
                tuple(float(v) for v in allowed_bai_raw)
                if allowed_bai_raw
                else (21.7,)
            )
            pscube_uid_raw = ptown_raw.get("pscube_uid")
            ptown = PtownConfig(
                shop_url=ptown_raw["shop_url"],
                shop_id=int(ptown_raw["shop_id"]),
                pscube_uid=str(pscube_uid_raw) if pscube_uid_raw else None,
                allowed_bai=allowed_bai,
            )
        papimo_raw = sources.get("papimo")
        papimo = None
        if papimo_raw:
            rates = tuple(
                PapimoRateConfig(
                    bai=float(rate["bai"]),
                    machine_index_path=str(rate["machine_index_path"]),
                    rate_suffix=str(rate["rate_suffix"]),
                )
                for rate in (papimo_raw.get("rates") or [])
            )
            papimo = PapimoConfig(
                store_code=str(papimo_raw["store_code"]),
                base_url=str(papimo_raw.get("base_url", "https://papimo.jp")),
                day_depth=int(papimo_raw.get("day_depth", 3)),
                rates=rates,
            )
        twitter_raw = sources.get("twitter") or {}
        twitter_handle = twitter_raw.get("handle")
        shops[key] = ShopConfig(
            key=key,
            name=shop["name"],
            prefecture=shop.get("prefecture", ""),
            slot_count=int(shop.get("slot_count", 0)),
            event_days=[int(d) for d in shop.get("event_days", [])],
            minrepo_tag_url=minrepo["tag_url"],
            minrepo_tag_slug=minrepo["tag_slug"],
            ptown=ptown,
            papimo=papimo,
            twitter_handle=str(twitter_handle).lstrip("@") if twitter_handle else None,
        )

    return AppConfig(
        scraping=scraping,
        storage=storage,
        default_year=int(analysis_raw.get("default_year", 2026)),
        shops=shops,
    )
