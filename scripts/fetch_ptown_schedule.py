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
from slot_analyzer.scrapers.ptown_schedule import PtownScheduleScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ぱちタウン最新情報（来店・取材）を取得して保存する")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--no-refresh", action="store_true", help="タグ反映をスキップ")
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1
    if shop.ptown is None:
        print(f"Shop {args.shop} has no ptown configuration", file=sys.stderr)
        return 1

    scraper = PtownScheduleScraper(config, shop)
    events = scraper.fetch_visit_events()
    store = SqliteStore(config.storage.sqlite_path)
    saved = store.save_ptown_visit_events(events)
    print(f"Fetched {len(events)} visit events, saved {saved}", flush=True)

    for event in events[:10]:
        visitor = event.visitor_name or "-"
        print(
            f"  {event.business_date} [{event.event_type}] {event.event_title} / {visitor}",
            flush=True,
        )
    if len(events) > 10:
        print(f"  ... and {len(events) - 10} more", flush=True)

    if not args.no_refresh:
        refreshed = store.refresh_minrepo_tags(shop.key)
        print(f"Refreshed tags for {refreshed} machine rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
