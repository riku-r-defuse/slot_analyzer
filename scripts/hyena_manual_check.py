#!/usr/bin/env python3
"""店頭手入力 → 精密ハイエナ判定 → Discord 通知."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.hyena_manual import parse_manual_flags
from slot_analyzer.hyena_manual_service import run_manual_check


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ハイエナ手入力確認（V / 1G / 赤7 / 前々回 / ガイア / 初当たりG）"
    )
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--dai", required=True, help="台番")
    parser.add_argument("--v", help="V揃い: yes/no")
    parser.add_argument("--1g", dest="announce_1g", help="1G告知: yes/no")
    parser.add_argument("--aka7", help="前回赤7契機: yes/no")
    parser.add_argument(
        "--prev-prev",
        help="前々回区分: yugu_a|yugu_b|yugu_c|yugu_d|reigu_a|reigu_b",
    )
    parser.add_argument(
        "--gaea",
        help="ガイア: none|bell1|bell2|yes（抜けのみ）",
    )
    parser.add_argument(
        "--gaea-symbol",
        help="ガイア1ベル時の前回図柄: V|zero|red7|GOD",
    )
    parser.add_argument(
        "--first-hit",
        help="初当たりG: within|over または 37内|38+",
    )
    parser.add_argument("--first-hit-g", type=int, help="初当たり後の経過G（数値）")
    parser.add_argument("--cycle-pt", type=int, help="東リベ: 液晶周期pt")
    parser.add_argument(
        "--exit",
        dest="cycle_exit",
        help="東リベ: 打ち出し契機 at|rb|reset",
    )
    parser.add_argument("--green-stage", help="東リベ: 緑ステチェン yes|no")
    parser.add_argument("--cycle-noise", help="東リベ: 周期ノイズ yes|no")
    parser.add_argument("--cycle-in-first", help="東リベ: 1周期以内 yes|no")
    parser.add_argument(
        "--revenge",
        help="東リベ: kakenuke|tenjou|revenge_ch|normal",
    )
    parser.add_argument(
        "--sub-lcd",
        help="東リベ: itigo_red|kisaki_purple|draken_red|maiki_red|...",
    )
    parser.add_argument("--date", default=None, help="YYYY-MM-DD")
    parser.add_argument(
        "--machine",
        default=None,
        help="million_god_kiseki / sao2_online2（自動判定）",
    )
    parser.add_argument(
        "--channel",
        default="hyena",
        help="Discord channel key（既定: hyena）",
    )
    parser.add_argument("--no-notify", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    biz = date.fromisoformat(args.date) if args.date else None
    manual = parse_manual_flags(
        v=args.v,
        announce_1g=args.announce_1g,
        aka7=args.aka7,
        prev_prev=args.prev_prev,
        gaea=args.gaea,
        gaea_symbol=args.gaea_symbol,
        first_hit=args.first_hit,
        first_hit_g=args.first_hit_g,
        cycle_pt=args.cycle_pt,
        cycle_exit=args.cycle_exit,
        green_stage=args.green_stage,
        cycle_noise=args.cycle_noise,
        cycle_in_first=args.cycle_in_first,
        revenge=args.revenge,
        sub_lcd=args.sub_lcd,
    )
    channel = None if args.no_notify else args.channel

    try:
        hits, message = run_manual_check(
            args.shop,
            args.dai,
            manual,
            business_date=biz,
            discord_channel=channel,
            notify=not args.no_notify,
        )
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1

    print(message)
    print(f"\nhits={len(hits)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
