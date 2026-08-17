#!/usr/bin/env python3
"""朝出した本命の答え合わせ（目標の得点板）。

  python scripts/run_setting_scoreboard.py
  python scripts/run_setting_scoreboard.py --as-of 2026-08-17 --no-notify
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.setting_scoreboard import grade_and_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="朝本命の店別成績（研究やり直しではない）")
    p.add_argument("--as-of", default=None, help="この日の前日を判定（既定は今日）")
    p.add_argument("--shop", action="append", default=[], help="対象店。複数回可")
    p.add_argument("--no-notify", action="store_true")
    p.add_argument("--no-force", action="store_true", help="既存採点を再利用")
    return p


def main() -> int:
    args = build_parser().parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    shops = tuple(args.shop) if args.shop else None
    board = grade_and_report(
        as_of=as_of,
        shops=shops,
        notify=not args.no_notify,
        force=not args.no_force,
    )
    print(board.get("discord_plain") or "")
    paths = board.get("paths") or {}
    for k, v in paths.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
