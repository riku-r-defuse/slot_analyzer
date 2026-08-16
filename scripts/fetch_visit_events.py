#!/usr/bin/env python3
"""来店・取材イベント取得（ぱちタウン + X公開TL。XはAPI不要・無料）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import load_config
from slot_analyzer.parsers.ptown_schedule_parser import merge_visit_events
from slot_analyzer.scrapers.ptown_schedule import PtownScheduleScraper
from slot_analyzer.scrapers.twitter_visits import TwitterVisitScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="来店情報（ぱちタウン最新情報 / X公開タイムライン）を取得して保存する"
    )
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--no-refresh", action="store_true", help="タグ反映をスキップ")
    parser.add_argument("--skip-ptown", action="store_true")
    parser.add_argument("--skip-twitter", action="store_true")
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
    if not shop.has_visit_source:
        print(f"Shop {args.shop} has no visit sources (ptown/twitter)", file=sys.stderr)
        return 1

    events = []
    if shop.ptown is not None and not args.skip_ptown:
        try:
            ptown_events = PtownScheduleScraper(config, shop).fetch_visit_events()
            print(f"ptown: {len(ptown_events)} events", flush=True)
            events.extend(ptown_events)
        except Exception as exc:
            print(f"ptown visit fetch failed: {exc}", file=sys.stderr)
            if shop.twitter_handle is None or args.skip_twitter:
                return 1

    if shop.twitter_handle and not args.skip_twitter:
        try:
            twitter_events = TwitterVisitScraper(config, shop).fetch_visit_events()
            print(f"twitter @{shop.twitter_handle}: {len(twitter_events)} events", flush=True)
            events.extend(twitter_events)
        except Exception as exc:
            print(f"twitter visit fetch failed: {exc}", file=sys.stderr)
            if not events:
                return 1

    events = merge_visit_events(events)
    store = SqliteStore(config.storage.sqlite_path)
    saved = store.save_ptown_visit_events(events)
    print(f"Fetched {len(events)} visit events, saved {saved}", flush=True)

    for event in events[:15]:
        visitor = event.visitor_name or "-"
        print(
            f"  {event.business_date} [{event.event_type}/{event.source}] "
            f"{event.event_title} / {visitor}",
            flush=True,
        )
    if len(events) > 15:
        print(f"  ... and {len(events) - 15} more", flush=True)

    if not args.no_refresh:
        refreshed = store.refresh_minrepo_tags(shop.key)
        print(f"Refreshed tags for {refreshed} machine rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
