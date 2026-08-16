#!/usr/bin/env python3
"""設定狙いの日次予測・検証 CLI.

Examples:
  python scripts/setting_pred.py init
  python scripts/setting_pred.py set --shop 新堀川 --hypothesis "7末が厚い" --confidence B --action skip
  python scripts/setting_pred.py set --shop 新堀川 --pick "北斗:0601:スコア高" --action play --play-day
  python scripts/setting_pred.py verify --shop 新堀川 --grade o --note "差枚+挙動一致"
  python scripts/setting_pred.py show
  python scripts/setting_pred.py summary --days 28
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

from slot_analyzer.config import load_config
from slot_analyzer.setting_pred import (
    ensure_day,
    format_day,
    format_summary,
    iter_day_files,
    load_day,
    parse_pick,
    pred_path,
    resolve_shop_key,
    save_day,
    set_shop_prediction,
    set_verification,
    summarize,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="設定狙い 日次予測・検証")
    parser.add_argument(
        "--date",
        default=None,
        help="営業日 YYYY-MM-DD（省略時は今日）",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="その日の予測ファイルを作成")
    p_init.add_argument("--overwrite", action="store_true")

    p_show = sub.add_parser("show", help="予測内容を表示")
    p_show.add_argument("--path", action="store_true", help="ファイルパスだけ表示")

    p_set = sub.add_parser("set", help="店舗の予測を書く")
    p_set.add_argument("--shop", required=True, help="新堀川 / オメガ / アミューズ など")
    p_set.add_argument("--hypothesis", default=None, help="その日の仮説を1つ")
    p_set.add_argument("--confidence", default=None, choices=["A", "B", "C", "a", "b", "c"])
    p_set.add_argument("--action", default=None, choices=["play", "skip"])
    p_set.add_argument(
        "--pick",
        action="append",
        default=[],
        help="本命 機種:台番:理由（複数可）",
    )
    p_set.add_argument("--replace-picks", action="store_true", help="本命を置き換え")
    p_set.add_argument("--clear-picks", action="store_true")
    p_set.add_argument("--play-day", action="store_true", help="実戦日フラグON")
    p_set.add_argument("--no-play-day", action="store_true", help="実戦日フラグOFF")
    p_set.add_argument("--bankroll-note", default=None)

    p_ver = sub.add_parser("verify", help="閉店後の採点")
    p_ver.add_argument("--shop", required=True)
    p_ver.add_argument(
        "--grade",
        required=True,
        help="o / delta / x / skip_correct / pending（○△×も可）",
    )
    p_ver.add_argument("--note", default="", help="検証メモ")
    p_ver.add_argument("--result-dai", default=None)
    p_ver.add_argument("--result-diff", default=None, help="差枚などメモ用")
    p_ver.add_argument("--result-note", default="")

    p_sum = sub.add_parser("summary", help="期間の精度まとめ")
    p_sum.add_argument("--days", type=int, default=28)

    return parser


def _business_date(raw: str | None) -> date:
    if not raw:
        return date.today()
    return date.fromisoformat(raw)


def _shop_names() -> dict[str, str]:
    cfg = load_config()
    return {key: shop.name for key, shop in cfg.shops.items()}


def cmd_init(args: argparse.Namespace) -> int:
    d = _business_date(args.date)
    path, payload, created = ensure_day(d, overwrite=args.overwrite)
    state = "作成" if created else "既存"
    print(f"{state}: {path}")
    print(format_day(payload, shop_names=_shop_names()))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    d = _business_date(args.date)
    path = pred_path(d)
    if args.path:
        print(path)
        return 0 if path.exists() else 1
    payload = load_day(d)
    if payload is None:
        print(f"なし: {path}（先に init）", file=sys.stderr)
        return 1
    print(format_day(payload, shop_names=_shop_names()))
    print(f"file: {path}")
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    d = _business_date(args.date)
    path, payload, _ = ensure_day(d)
    shop_key = resolve_shop_key(args.shop)
    picks = [parse_pick(raw) for raw in args.pick] if args.pick else None
    set_shop_prediction(
        payload,
        shop_key,
        hypothesis=args.hypothesis,
        confidence=args.confidence,
        action=args.action,
        picks=picks,
        replace_picks=args.replace_picks,
        clear_picks=args.clear_picks,
    )
    if args.play_day:
        payload["play_day"] = True
    if args.no_play_day:
        payload["play_day"] = False
    if args.bankroll_note is not None:
        payload["bankroll_note"] = args.bankroll_note
    path = save_day(payload)
    print(f"更新: {path}")
    print(format_day(payload, shop_names=_shop_names()))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    d = _business_date(args.date)
    payload = load_day(d)
    if payload is None:
        print(f"なし: {pred_path(d)}（先に init/set）", file=sys.stderr)
        return 1
    shop_key = resolve_shop_key(args.shop)
    result = None
    if args.result_dai or args.result_diff or args.result_note:
        result = {
            "dai": args.result_dai or "",
            "diff": args.result_diff or "",
            "note": args.result_note or "",
        }
    set_verification(
        payload,
        shop_key,
        grade=args.grade,
        notes=args.note,
        result=result,
    )
    path = save_day(payload)
    print(f"採点: {path}")
    print(format_day(payload, shop_names=_shop_names()))
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    paths = iter_day_files(days=args.days)
    if not paths:
        print("予測ファイルがありません（init から）")
        return 0
    summary = summarize(paths)
    print(format_summary(summary, shop_names=_shop_names()))
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    handlers = {
        "init": cmd_init,
        "show": cmd_show,
        "set": cmd_set,
        "verify": cmd_verify,
        "summary": cmd_summary,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
