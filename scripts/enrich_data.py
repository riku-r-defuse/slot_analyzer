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
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.ptown import PtownScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="派生項目・メタデータを反映してCSVを再出力する")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--enriched", action="store_true", help="みんレポ結合CSVも出力")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1

    store = SqliteStore(config.storage.sqlite_path)

    island_count = 0
    if shop.machine_data_backend is not None:
        try:
            if shop.machine_data_backend == "papimo":
                scraper = PapimoScraper(config, shop)
            else:
                scraper = PtownScraper(config, shop)
            models = scraper.fetch_machine_models()
            island_count = store.sync_islands_from_machine_models(shop.key, models)
        except Exception as exc:
            print(f"Island sync skipped (machine list fetch failed): {exc}", flush=True)

    updated = store.refresh_derived_fields(shop.key)
    papimo_updated = 0
    if shop.machine_data_backend == "papimo":
        papimo_updated = store.refresh_papimo_computed_fields(shop.key)
    machines, tails = store.refresh_minrepo_highlight_tables(shop.key)
    minrepo = store.refresh_minrepo_tags(shop.key)
    birthdays = store.refresh_birthday_tags(shop.key)
    scored = store.refresh_setting_scores(shop.key)
    strong = store.refresh_strong_pick(shop.key)
    reset_n = store.refresh_reset_judgments(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    print(f"Island mappings synced: {island_count}", flush=True)
    print(f"Derived fields refreshed for {updated} rows", flush=True)
    if papimo_updated:
        print(
            f"PAPIMO computed fields refreshed for {papimo_updated} rows",
            flush=True,
        )
    print(
        f"Minrepo highlights reparsed: {machines} machines, {tails} tails",
        flush=True,
    )
    print(f"Minrepo tags refreshed for {minrepo} rows", flush=True)
    print(f"Birthday tags refreshed for {birthdays} rows", flush=True)
    print(f"Setting scores refreshed for {scored} rows", flush=True)
    print(f"Strong picks refreshed for {strong} rows", flush=True)
    print(f"Reset judgments refreshed for {reset_n} rows", flush=True)
    print(f"Exported CSV to {csv_path}", flush=True)

    if args.enriched:
        enriched_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
        store.export_enriched_machine_daily_csv(shop.key, enriched_path)
        print(f"Exported enriched CSV to {enriched_path}", flush=True)

    missing_never = store.load_missing_detail_dai(shop.key)
    missing_recent = store.load_missing_detail_dai_for_recent_days(
        shop.key,
        shop.papimo.day_depth if shop.papimo else 8,
    )
    print(f"Missing detail dai (never): {len(missing_never)}", flush=True)
    print(f"Missing detail dai (recent 8d): {len(missing_recent)}", flush=True)
    if missing_recent:
        preview = ", ".join(missing_recent[:10])
        suffix = " ..." if len(missing_recent) > 10 else ""
        print(f"  recent: {preview}{suffix}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
