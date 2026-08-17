# -*- coding: utf-8 -*-
"""P'sCUBE 認証(403)時に headed Chrome で台別一覧を取得する。

Usage:
  python scripts/fetch_ptown_listing_browser.py --shop super_dome_shinhorikawa --days 3
  python scripts/fetch_ptown_listing_browser.py --shop kyoto_ekimae_lucky --days 3
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.config import load_config
from slot_analyzer.pscube_warm import fetch_listing_via_browser
from slot_analyzer.storage.sqlite_store import SqliteStore


def _safe_print(message: str) -> None:
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(
            message.encode(enc, errors="replace").decode(enc, errors="replace"),
            flush=True,
        )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="headed Chrome でぱちタウン台別一覧を取得")
    p.add_argument("--shop", required=True)
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--max-machines", type=int, default=None)
    p.add_argument("--headless", action="store_true")
    p.add_argument("--no-save", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None or shop.ptown is None or not shop.ptown.pscube_uid:
        print(f"shop/ptown/pscube_uid missing: {args.shop}", file=sys.stderr)
        return 1

    day_offsets = tuple(range(max(1, min(args.days, 8))))
    result = fetch_listing_via_browser(
        config,
        shop,
        day_offsets=day_offsets,
        max_machines=args.max_machines,
        headless=args.headless,
        profile_dir=playwright_profile_dir(),
    )
    _safe_print(f"Fetched {len(result.records)} machine-day records")
    if args.no_save:
        return 0

    store = SqliteStore(config.storage.sqlite_path)
    island_count = store.sync_islands_from_machine_models(shop.key, result.models)
    saved = store.save_machine_daily_records(result.records)
    store.refresh_derived_fields(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    _safe_print(f"Synced islands={island_count} saved={saved} csv={csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
