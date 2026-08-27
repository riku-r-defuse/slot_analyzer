#!/usr/bin/env python3
"""座る日○率（目標50%）の実験測定。

  python scripts/run_setting_sit_goal.py
  python scripts/run_setting_sit_goal.py --as-of 2026-08-27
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

from slot_analyzer.setting_scoreboard import build_scoreboard
from slot_analyzer.setting_sit_goal import format_sit_goal_md, run_sit_goal


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="座る日○率の実験測定（重みは変えない）")
    p.add_argument("--as-of", default=None, help="この日の前日までを判定（既定は今日）")
    p.add_argument("--shop", action="append", default=[], help="対象店。複数回可")
    p.add_argument(
        "--no-write-rules",
        action="store_true",
        help="ゲート通過でも sit_rules を書かない",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    shops = tuple(args.shop) if args.shop else None
    board = build_scoreboard(as_of=as_of, shops=shops)
    goal = board.get("sit_goal") or run_sit_goal(
        board,
        sit_rules=board.get("sit_rules"),
        persist_rules=False,
    )
    if not args.no_write_rules and board.get("sit_rules"):
        from slot_analyzer.setting_sit import write_sit_rules

        write_sit_rules(board["sit_rules"])
        goal["sit_rules"] = board["sit_rules"]
    print(format_sit_goal_md(goal))
    for k, v in (goal.get("paths") or {}).items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
