#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import load_config
from slot_analyzer.scrapers.papimo_slump import PapimoSlumpScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def _resolve_slump_min_date(store: SqliteStore, shop_key: str, recent_days: int) -> str:
    """DB上の最新日を基準に recent_days 分を対象にする（当日ズレで古い日が漏れない）。"""
    import sqlite3

    with sqlite3.connect(store._db_path) as conn:
        row = conn.execute(
            """
            SELECT MIN(date), MAX(date)
            FROM ptown_machine_daily
            WHERE shop_key = ?
            """,
            (shop_key,),
        ).fetchone()
    if row and row[1]:
        max_date = date.fromisoformat(row[1])
        min_stored = date.fromisoformat(row[0])
        window_start = max_date - timedelta(days=max(recent_days, 1) - 1)
        return max(min_stored, window_start).isoformat()
    return (date.today() - timedelta(days=max(recent_days, 1) - 1)).isoformat()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PAPIMO スランプグラフから差枚を取得する")
    parser.add_argument("--shop", default="entertainment_omega_teramachi")
    parser.add_argument("--recent-days", type=int, default=8)
    parser.add_argument("--force", action="store_true", help="差枚取得済みも再取得する")
    parser.add_argument("--limit", type=int, default=None, help="取得件数上限")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1
    if shop.machine_data_backend != "papimo" or shop.papimo is None:
        print(f"Shop {args.shop} is not configured for PAPIMO", file=sys.stderr)
        return 0

    store = SqliteStore(config.storage.sqlite_path)
    scraper = PapimoSlumpScraper(config, shop)
    min_date = _resolve_slump_min_date(store, shop.key, args.recent_days)

    if args.force:
        targets = store.load_slump_diff_rows(shop.key, min_date=min_date)
    else:
        targets = store.load_missing_slump_diff_rows(shop.key, min_date=min_date)

    if args.limit is not None:
        targets = targets[: args.limit]

    print(f"差枚取得対象: {len(targets)} 件", flush=True)
    if not targets:
        return 0

    saved = 0
    failed = 0
    for index, row in enumerate(targets, start=1):
        business_date = date.fromisoformat(row["date"])
        try:
            diff = scraper.fetch_diff_coins(
                cd_dai=row["cd_dai"],
                cd_kisyu=row["cd_kisyu"],
                business_date=business_date,
            )
        except Exception as exc:
            failed += 1
            print(
                f"[{index}/{len(targets)}] {row['date']} dai={row['cd_dai']} "
                f"diff=ERROR ({exc})",
                flush=True,
            )
            continue
        if diff is None:
            failed += 1
            print(
                f"[{index}/{len(targets)}] {row['date']} dai={row['cd_dai']} diff=FAILED",
                flush=True,
            )
            continue
        store.update_diff_coins(
            shop_key=row["shop_key"],
            business_date=row["date"],
            cd_dai=row["cd_dai"],
            diff_coins=diff,
        )
        saved += 1
        if index <= 10 or index % 50 == 0 or index == len(targets):
            print(
                f"[{index}/{len(targets)}] {row['date']} dai={row['cd_dai']} diff={diff}",
                flush=True,
            )

    store.refresh_papimo_computed_fields(shop.key)
    store.refresh_derived_fields(shop.key)
    store.refresh_setting_scores(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    enriched_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    store.export_enriched_machine_daily_csv(shop.key, enriched_path)
    print(f"Saved diff_coins for {saved} rows ({failed} failed)", flush=True)
    print(f"Exported CSV to {csv_path}", flush=True)
    print(f"Exported enriched CSV to {enriched_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
