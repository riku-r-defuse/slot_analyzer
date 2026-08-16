#!/usr/bin/env python3
"""設定予測を自動下書き・自動採点して Discord に送る。

  python scripts/run_setting_pred_daily.py morning
  python scripts/run_setting_pred_daily.py evening
  python scripts/run_setting_pred_daily.py morning --no-notify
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

from slot_analyzer.setting_pred_auto import run_backtest, run_evening, run_morning


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="設定予測 自動下書き/採点")
    parser.add_argument("mode", choices=["morning", "evening", "both", "backtest"])
    parser.add_argument("--date", default=None, help="YYYY-MM-DD")
    parser.add_argument("--start", default=None, help="backtest開始日 YYYY-MM-DD")
    parser.add_argument("--end", default=None, help="backtest終了日 YYYY-MM-DD")
    parser.add_argument("--force", action="store_true", help="既存仮説/採点を上書き")
    parser.add_argument("--no-notify", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    d = date.fromisoformat(args.date) if args.date else None
    notify = not args.no_notify
    if args.mode == "backtest":
        start = date.fromisoformat(args.start) if args.start else date(2026, 7, 14)
        end = date.fromisoformat(args.end) if args.end else date(2026, 7, 23)
        print(run_backtest(start=start, end=end, notify=notify))
        return 0
    if args.mode in {"morning", "both"}:
        print(run_morning(business_date=d, force=args.force, notify=notify))
        print()
    if args.mode in {"evening", "both"}:
        print(run_evening(business_date=d, force=args.force, notify=notify))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
