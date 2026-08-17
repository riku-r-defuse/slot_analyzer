#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.config import load_config
from slot_analyzer.scrapers.ptown_detail import PtownDetailScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="詳細未取得台の再取得とデータ整理")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="取得せず件数のみ表示")
    parser.add_argument(
        "--clone-profile",
        action="store_true",
        help="Playwright プロファイルを work コピーに複製してロック回避",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None or shop.ptown is None:
        print("Unknown or misconfigured shop", file=sys.stderr)
        return 1

    store = SqliteStore(config.storage.sqlite_path)
    missing_dai = store.load_missing_detail_dai(shop.key)
    print(f"詳細未取得台: {len(missing_dai)} 台", flush=True)
    if missing_dai:
        preview = ", ".join(missing_dai[:15])
        suffix = " ..." if len(missing_dai) > 15 else ""
        print(f"  {preview}{suffix}", flush=True)

    if args.dry_run or not missing_dai:
        return 0

    unlock_script = PROJECT_ROOT / "scripts" / "unlock_playwright_profile.py"
    if unlock_script.exists():
        subprocess.run([sys.executable, str(unlock_script)], check=False)
        time.sleep(3)

    profile_dir = playwright_profile_dir()
    if args.clone_profile:
        work_profile = profile_dir.parent / f"{profile_dir.name}_work"
        if work_profile.exists():
            shutil.rmtree(work_profile, ignore_errors=True)
        print(f"Cloning profile -> {work_profile}", flush=True)
        shutil.copytree(profile_dir, work_profile, dirs_exist_ok=True)
        profile_dir = work_profile

    scraper = PtownDetailScraper(
        config,
        shop,
        profile_dir=profile_dir,
        workers=args.workers,
        headless=args.headless,
    )
    saved = 0

    def save_table(records) -> None:
        nonlocal saved
        saved += store.save_detail_records(records)

    print("Chrome が起動します...", flush=True)
    records = scraper.fetch_detail_records(
        table_numbers=missing_dai,
        on_table=save_table,
    )
    store.refresh_derived_fields(shop.key)
    store.refresh_setting_scores(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    enriched_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    store.export_enriched_machine_daily_csv(shop.key, enriched_path)
    print(f"Fetched {len(records)} records, saved {saved}", flush=True)
    print(f"Exported CSV to {csv_path}", flush=True)
    print(f"Exported enriched CSV to {enriched_path}", flush=True)
    remaining = store.load_missing_detail_dai(shop.key)
    print(f"Remaining missing detail dai: {len(remaining)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
