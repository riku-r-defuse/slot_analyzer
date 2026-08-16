#!/usr/bin/env python3
"""既存台日データへリセ/据え判定をバックフィルして DB に残す.

  python scripts/backfill_reset_judgments.py
  python scripts/backfill_reset_judgments.py --shop super_dome_shinhorikawa
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.config import load_config, load_shop_rollout
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="リセ/据え判定を DB に書き込む")
    p.add_argument("--shop", action="append", default=[], help="対象店（複数可）")
    return p


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    store = SqliteStore(config.storage.sqlite_path)
    shops = list(args.shop)
    if not shops:
        rollout = load_shop_rollout()
        shops = list(rollout.get("daily_fetch") or [])
        if not shops:
            shops = ["super_dome_shinhorikawa", "entertainment_omega_teramachi"]
    for shop_key in shops:
        n = store.refresh_reset_judgments(shop_key)
        print(f"{shop_key}: reset judgments={n}", flush=True)
        csv_path = config.storage.csv_dir / f"{shop_key}_ptown_machine_daily.csv"
        store.export_machine_daily_csv(shop_key, csv_path)
        enriched = config.storage.csv_dir / f"{shop_key}_ptown_machine_daily_enriched.csv"
        store.export_enriched_machine_daily_csv(shop_key, enriched)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
