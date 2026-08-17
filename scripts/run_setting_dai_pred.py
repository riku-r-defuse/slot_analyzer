#!/usr/bin/env python3
"""台別の高設定予測.

  python scripts/run_setting_dai_pred.py predict --date 2026-07-24
  python scripts/run_setting_dai_pred.py backtest --start 2026-07-14 --end 2026-07-23
  python scripts/run_setting_dai_pred.py backtest --start 2026-07-14 --end 2026-07-23 --top 10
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

from slot_analyzer.discord_notify import send_discord_message, try_send_discord_message
from slot_analyzer.setting_dai_pred import (
    format_discord_picks,
    run_backtest,
    save_day_prediction,
    verify_day,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="台別高設定予測")
    p.add_argument("mode", choices=["predict", "verify", "backtest"])
    p.add_argument("--date", default=None)
    p.add_argument("--start", default="2026-07-14")
    p.add_argument("--end", default="2026-07-23")
    p.add_argument("--shop", default="super_dome_shinhorikawa")
    p.add_argument("--top", type=int, default=5)
    p.add_argument(
        "--all-confidence",
        action="store_true",
        help="Discordにmedium/lowも含める（既定は朝一本命=highのみ）",
    )
    p.add_argument("--no-notify", action="store_true")
    p.add_argument("--force", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.mode == "backtest":
        text = run_backtest(
            start=date.fromisoformat(args.start),
            end=date.fromisoformat(args.end),
            shops=(args.shop,),
            top_n=args.top,
        )
        print(text)
        if not args.no_notify:
            # まとめ行だけ送る
            summary = "\n".join(
                line for line in text.splitlines() if line.startswith("- ") or line.startswith("# 台別")
            )
            try_send_discord_message(
                summary[:1800],
                channel="morning",
                username="setting_dai",
            )
        return 0

    d = date.fromisoformat(args.date) if args.date else date.today()
    if args.mode == "predict":
        path = save_day_prediction(d, shops=(args.shop,), top_n=max(args.top, 10))
        msg = format_discord_picks(
            d,
            shop_key=args.shop,
            top_n=args.top,
            min_confidence="low" if args.all_confidence else "high",
            max_morning_picks=args.top if args.all_confidence else min(3, args.top),
        )
        print(path)
        print(msg)
        if not args.no_notify:
            ok = try_send_discord_message(
                msg, channel="morning", username="setting_dai"
            )
            if not ok:
                print("discord notify failed (prediction file already saved)", flush=True)
        return 0

    path = verify_day(d, force=args.force, shop_keys=(args.shop,))
    print(path or "no prediction file")
    return 0 if path else 1


if __name__ == "__main__":
    raise SystemExit(main())
