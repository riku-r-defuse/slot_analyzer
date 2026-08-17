#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.pscube_client import WarmupBlockedError
from slot_analyzer.pscube_warm import (
    apply_saved_cookies,
    fetch_listing_via_browser,
    is_listing_blocked_error,
    warm_pscube_cookies,
)
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.ptown import PtownScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="台別一覧データを取得して保存する（ぱちタウン / PAPIMO）",
    )
    parser.add_argument(
        "--shop",
        default="super_dome_shinhorikawa",
        help="config/shops.yaml の店舗キー",
    )
    parser.add_argument(
        "--max-machines",
        type=int,
        default=None,
        help="取得する最大機種数（動作確認用）",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=8,
        help="取得する過去日数（ぱちタウン最大8日、PAPIMOは設定の day_depth まで）",
    )
    parser.add_argument(
        "--skip-today",
        action="store_true",
        help="当日(offset=0)を除き、昨日以前だけ取得する",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="SQLite/CSVへ保存せず取得結果のみ表示",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="標準出力に表示する件数",
    )
    parser.add_argument(
        "--browser-listing",
        action="store_true",
        help="curlを使わず最初からPlaywrightで一覧取得する",
    )
    parser.add_argument(
        "--no-browser-fallback",
        action="store_true",
        help="403時のブラウザフォールバックを無効化",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="ブラウザ経路をヘッドレスで実行（CF時は失敗しやすい）",
    )
    return parser


def _day_count(shop: ShopConfig, requested_days: int) -> int:
    backend = shop.machine_data_backend
    if backend == "papimo" and shop.papimo is not None:
        return max(1, min(requested_days, shop.papimo.day_depth))
    return max(1, min(requested_days, 8))


def _fetch_ptown_with_resilience(
    *,
    config,
    shop: ShopConfig,
    day_offsets: tuple[int, ...],
    max_machines: int | None,
    browser_listing: bool,
    allow_browser_fallback: bool,
    headless: bool,
):
    profile = playwright_profile_dir()

    if browser_listing:
        print("listing_mode=browser (forced)", flush=True)
        result = fetch_listing_via_browser(
            config,
            shop,
            day_offsets=day_offsets,
            max_machines=max_machines,
            headless=headless,
            profile_dir=profile,
            cdp_url=os.environ.get("PSCUBE_CDP_URL"),
        )
        return result.models, result.records, "browser"

    scraper = PtownScraper(config, shop)
    assert shop.ptown is not None and shop.ptown.pscube_uid

    def _browser_fallback(reason: BaseException):
        if not allow_browser_fallback or not is_listing_blocked_error(reason):
            print(f"listing_blocked: {reason}", file=sys.stderr, flush=True)
            raise reason
        print(
            f"listing_blocked_403: curl失敗のため browser fallback します: {reason}",
            flush=True,
        )
        print("browser fallback: headed Chrome で再試行", flush=True)
        result = fetch_listing_via_browser(
            config,
            shop,
            day_offsets=day_offsets,
            max_machines=max_machines,
            headless=False,
            profile_dir=profile,
            cdp_url=os.environ.get("PSCUBE_CDP_URL"),
        )
        print(
            f"browser fallback ok: models={len(result.models)} "
            f"records={len(result.records)}",
            flush=True,
        )
        return result.models, result.records, "browser"

    # 1) 保存済み CF cookie → curl。無ければ素の curl。
    try:
        if apply_saved_cookies(scraper._client, config.storage.data_dir):
            print("listing_mode=curl (saved cookies)", flush=True)
        else:
            print("listing_mode=curl", flush=True)
        models = scraper.fetch_machine_models()
        records = scraper.fetch_machine_daily_records(
            models=models,
            max_machines=max_machines,
            day_offsets=day_offsets,
        )
        return models, records, "api"
    except (WarmupBlockedError, Exception) as first_exc:
        if not allow_browser_fallback or not is_listing_blocked_error(first_exc):
            print(f"listing_blocked: {first_exc}", file=sys.stderr, flush=True)
            raise
        print(
            f"listing_blocked_403: cookie warm して curl 再試行します: {first_exc}",
            flush=True,
        )

    # 2) Playwright で CF 突破 → cookie 注入 → curl
    try:
        warm_pscube_cookies(
            shop_url=shop.ptown.shop_url,
            pscube_uid=shop.ptown.pscube_uid,
            client=scraper._client,
            profile_dir=profile,
            headless=headless,
            prefer_headed_on_challenge=True,
        )
        models = scraper.fetch_machine_models()
        records = scraper.fetch_machine_daily_records(
            models=models,
            max_machines=max_machines,
            day_offsets=day_offsets,
        )
        print("listing_mode=curl (after cookie warm)", flush=True)
        return models, records, "api"
    except (WarmupBlockedError, Exception) as warm_exc:
        return _browser_fallback(warm_exc)


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1

    backend = shop.machine_data_backend
    if backend is None:
        print(
            f"Shop {args.shop} has no machine data backend configured",
            file=sys.stderr,
        )
        return 0

    day_count = _day_count(shop, args.days)
    day_offsets = tuple(range(day_count))
    if args.skip_today:
        day_offsets = tuple(offset + 1 for offset in day_offsets)
        print(f"skip-today: day_offsets={day_offsets}", flush=True)
    store = SqliteStore(config.storage.sqlite_path)

    if backend == "papimo":
        scraper = PapimoScraper(config, shop)
        source_label = "PAPIMO"
        try:
            models = scraper.fetch_machine_models()
            source = "api"
        except Exception as exc:
            models = store.load_machine_models_from_db(shop.key)
            if not models:
                raise
            print(
                f"機種一覧取得失敗のためDBの機種リストを使用します: {exc}",
                file=sys.stderr,
            )
            source = "db"
        print(f"スロット機種 {len(models)} 種類（{source_label} / {shop.name} / {source}）")
        records = scraper.fetch_machine_daily_records(
            models=models,
            max_machines=args.max_machines,
            day_offsets=day_offsets,
        )
    else:
        source_label = "ぱちタウン"
        try:
            models, records, source = _fetch_ptown_with_resilience(
                config=config,
                shop=shop,
                day_offsets=day_offsets,
                max_machines=args.max_machines,
                browser_listing=args.browser_listing,
                allow_browser_fallback=not args.no_browser_fallback,
                headless=args.headless,
            )
        except Exception as exc:
            print(f"ぱちタウン一覧取得失敗: {exc}", file=sys.stderr)
            try:
                from slot_analyzer.discord_notify import try_send_discord_message

                try_send_discord_message(
                    "【要確認】P'sCUBE 一覧が CF/403 で失敗\n"
                    f"shop={args.shop}\n"
                    f"error={str(exc)[:240]}\n"
                    "Chrome(CFプロファイル)で認証後、再実行してください。",
                    channel="morning",
                    username="pscube_fetch",
                )
            except Exception:
                pass
            return 1
        print(f"スロット機種 {len(models)} 種類（{source_label} / {shop.name} / {source}）")

    print(f"Fetched {len(records)} machine-day records ({day_count} day(s) each)")

    for record in records[: args.limit]:
        count = "-" if record.toku_count is None else str(record.toku_count)
        ratio = "-" if record.toku_ratio is None else f"{record.toku_ratio:.1f}"
        print(
            f"{record.business_date.isoformat()} dai={record.cd_dai} "
            f"{record.machine_name} toku={count}/{ratio} "
            f"estG={record.estimated_total_g or '-'}"
        )

    if args.no_save:
        return 0

    island_count = (
        store.sync_islands_from_machine_models(shop.key, models)
        if source in {"api", "browser"}
        else 0
    )
    saved = store.save_machine_daily_records(records)
    store.refresh_derived_fields(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    store.export_machine_daily_csv(shop.key, csv_path)

    print(f"Synced {island_count} island mappings")
    print(f"Saved {saved} records to {config.storage.sqlite_path}")
    print(f"Exported CSV to {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
