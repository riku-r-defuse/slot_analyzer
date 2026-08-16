#!/usr/bin/env python3
"""Build morning Discord summary from DB + per-shop exit codes."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.daily_fetch_report import (  # noqa: E402
    format_morning_discord_message,
    summarize_shops,
)
from slot_analyzer.discord_notify import send_discord_message  # noqa: E402


def _parse_shop_exit(raw: str) -> tuple[str, int]:
    if "=" not in raw:
        raise argparse.ArgumentTypeError(f"expected shop_key=exit_code, got {raw!r}")
    shop_key, exit_s = raw.split("=", 1)
    return shop_key.strip(), int(exit_s.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="朝取得のDiscord要約を生成")
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--elapsed", type=int, required=True, help="所要時間（分）")
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Discord (morning channel) に送信する",
    )
    parser.add_argument(
        "shop_exits",
        nargs="+",
        type=_parse_shop_exit,
        help="shop_key=exit_code (例: super_dome_shinhorikawa=0)",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    shop_exits = dict(args.shop_exits)
    summaries = summarize_shops(shop_exits, days=args.days)
    message = format_morning_discord_message(
        summaries,
        elapsed_min=args.elapsed,
        days=args.days,
    )
    print(message, flush=True)
    if args.notify:
        send_discord_message(message, channel="morning")
        print("Discord notified", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
