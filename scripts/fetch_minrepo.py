#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import load_config
from slot_analyzer.scrapers.minrepo import MinRepoScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="みんレポから店舗の日次データを取得して保存する",
    )
    parser.add_argument(
        "--shop",
        default="super_dome_shinhorikawa",
        help="config/shops.yaml の店舗キー",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="取得する最大ページ数（未指定時は全ページ）",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="SQLite/CSVへ保存せず取得結果のみ表示",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="標準出力に表示する最新件数",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1

    scraper = MinRepoScraper(config, shop)
    summaries = scraper.fetch_daily_summaries(max_pages=args.max_pages)
    print(f"Fetched {len(summaries)} daily records from みんレポ ({shop.name})")

    for summary in summaries[: args.limit]:
        total = "-" if summary.total_diff is None else f"{summary.total_diff:+,}"
        avg = "-" if summary.avg_diff is None else f"{summary.avg_diff:+,}"
        avg_g = "-" if summary.avg_g is None else f"{summary.avg_g:,}"
        highlight_count = len(summary.machine_highlights) + len(summary.tail_highlights)
        print(
            f"{summary.date.isoformat()} ({summary.weekday}) "
            f"total={total} avg={avg} avg_g={avg_g} highlights={highlight_count}"
        )

    if args.no_save:
        return 0

    store = SqliteStore(config.storage.sqlite_path)
    saved = store.save_daily_summaries(summaries, event_days=shop.event_days)
    csv_path = config.storage.csv_dir / f"{shop.key}_minrepo_daily.csv"
    store.export_daily_csv(shop.key, csv_path)

    print(f"Saved {saved} records to {config.storage.sqlite_path}")
    print(f"Exported CSV to {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
