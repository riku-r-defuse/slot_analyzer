#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.ptown_detail import PtownDetailScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="台詳細（総回転数/BB/REG/初当たり）を取得して保存する（ぱちタウン / PAPIMO）",
    )
    parser.add_argument("--shop", default="super_dome_shinhorikawa", help="店舗キー")
    parser.add_argument("--max-tables", type=int, default=None, help="取得台数の上限")
    parser.add_argument("--headless", action="store_true", help="ヘッドレスChromeで実行")
    parser.add_argument("--no-save", action="store_true", help="保存せず表示のみ")
    parser.add_argument(
        "--force",
        action="store_true",
        help="取得済み台も再取得する",
    )
    parser.add_argument("--limit", type=int, default=20, help="表示件数")
    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="並列タブ数（1=従来の順次取得）",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="この日付の詳細未取得台だけ取得する（YYYY-MM-DD）",
    )
    parser.add_argument(
        "--recent-days",
        type=int,
        default=8,
        help="--date 未指定時、直近N日で詳細未取得の台を取得（default: 8）",
    )
    parser.add_argument(
        "--stale-proxy",
        action="store_true",
        help="detail 済みだが Hist proxy 全欠落の台を再取得（--force 相当の対象絞り）",
    )
    parser.add_argument(
        "--stale-proxy-limit",
        type=int,
        default=40,
        help="--stale-proxy 時の最大台数",
    )
    return parser


def _recent_days(shop: ShopConfig, requested_days: int) -> int:
    backend = shop.machine_data_backend
    if backend == "papimo" and shop.papimo is not None:
        return max(1, min(requested_days, shop.papimo.day_depth))
    return max(1, min(requested_days, 8))


def _load_table_numbers_from_db(sqlite_path: Path, shop_key: str) -> list[str]:
    with sqlite3.connect(sqlite_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT cd_dai
            FROM ptown_machine_daily
            WHERE shop_key = ?
            ORDER BY CAST(cd_dai AS INTEGER) ASC
            """,
            (shop_key,),
        ).fetchall()
    return [row[0] for row in rows]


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

    recent_days = _recent_days(shop, args.recent_days)
    store = SqliteStore(config.storage.sqlite_path)

    if backend == "papimo":
        scraper = PapimoScraper(config, shop)
    else:
        scraper = PtownDetailScraper(
            config,
            shop,
            headless=args.headless,
            workers=args.workers,
        )

    print("スロット台の一覧を取得中...", flush=True)
    try:
        table_numbers = scraper.list_table_numbers()
    except Exception as exc:
        table_numbers = _load_table_numbers_from_db(config.storage.sqlite_path, shop.key)
        if not table_numbers:
            raise
        print(
            f"機種一覧取得失敗のためDBの台番リストを使用します: {exc}",
            flush=True,
        )

    if not args.force:
        if args.stale_proxy:
            stale = store.load_stale_hist_proxy_dai(
                shop.key,
                recent_days,
                limit=args.stale_proxy_limit,
            )
            stale_set = set(stale)
            table_numbers = [dai for dai in table_numbers if dai in stale_set]
            print(
                f"Hist proxy 欠落（直近{recent_days}日）: {len(table_numbers)} 台",
                flush=True,
            )
        elif args.date:
            missing_dai = set(store.load_missing_detail_dai_for_date(shop.key, args.date))
            table_numbers = [dai for dai in table_numbers if dai in missing_dai]
            print(f"{args.date} の詳細未取得: {len(table_numbers)} 台", flush=True)
        else:
            missing_dai = set(
                store.load_missing_detail_dai_for_recent_days(
                    shop.key,
                    recent_days,
                )
            )
            all_dai = set(table_numbers)
            remaining = [dai for dai in table_numbers if dai in missing_dai]
            skipped = len(all_dai) - len(remaining)
            if skipped:
                print(
                    f"詳細取得済みをスキップ: {skipped} 台"
                    f"（直近{recent_days}日で未取得: {len(remaining)} 台）",
                    flush=True,
                )
            table_numbers = remaining

    if args.max_tables is not None:
        table_numbers = table_numbers[: args.max_tables]

    print(f"今回取得するスロット台: {len(table_numbers)} 台（低貸し除外）", flush=True)
    if not table_numbers:
        print("取得対象がありません。", flush=True)
        return 0

    if backend != "papimo":
        print("Chrome が起動します。初回は Cloudflare 認証に時間がかかる場合があります。", flush=True)

    saved_total = 0

    def save_table(records: list[MachineDetailRecord]) -> None:
        nonlocal saved_total
        if args.no_save:
            return
        saved_total += store.save_detail_records(records)

    if backend == "papimo":
        day_offsets = tuple(range(recent_days))
        records = scraper.fetch_detail_records(
            table_numbers=table_numbers,
            on_table=save_table,
            day_offsets=day_offsets,
        )
    else:
        records = scraper.fetch_detail_records(
            table_numbers=table_numbers,
            on_table=save_table,
        )
    print(f"Fetched {len(records)} detail records", flush=True)

    for record in records[: args.limit]:
        print(
            f"{record.business_date.isoformat()} dai={record.cd_dai} "
            f"{record.machine_name} G={record.total_g} "
            f"差枚={record.diff_coins} BB={record.bb_count} REG={record.reg_count} "
            f"合成={record.combined_prob} 最終G={record.final_game} "
            f"type={record.machine_type}",
            flush=True,
        )

    if not args.no_save:
        store.refresh_derived_fields(shop.key)
        store.refresh_setting_scores(shop.key)
        csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
        enriched_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
        store.export_machine_daily_csv(shop.key, csv_path)
        store.export_enriched_machine_daily_csv(shop.key, enriched_path)
        print(f"Saved {saved_total} records to {config.storage.sqlite_path}", flush=True)
        print(f"Exported CSV to {csv_path}", flush=True)
        print(f"Exported enriched CSV to {enriched_path}", flush=True)

    # 部分失敗を隠さない（朝の再試行トリガ）
    if args.date:
        still_missing = store.load_missing_detail_dai_for_date(shop.key, args.date)
    else:
        still_missing = store.load_missing_detail_dai_for_recent_days(
            shop.key, recent_days
        )
    if still_missing and not args.force:
        print(
            f"detail still missing: {len(still_missing)} dai → exit=1",
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
