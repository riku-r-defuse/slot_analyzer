#!/usr/bin/env python3
"""ゴッド台のみ詳細取得して SQLite を更新（Hist proxy 用）. Discord 通知なし."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import os

os.environ["SLOT_ANALYZER_BROWSER_ROLE"] = "hyena"
from slot_analyzer.browser_profiles import isolate_hyena_from_daily_cdp

isolate_hyena_from_daily_cdp()

from slot_analyzer.config import load_config
from slot_analyzer.hyena_fetch import fetch_god_machine_details


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ゴッド台詳細を取得して SQLite に保存（ハイエナ Hist proxy 更新）",
    )
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument(
        "--machine",
        default="million_god_kiseki",
        help="hyena_rules.yaml の machines キー",
    )
    parser.add_argument(
        "--all-shops",
        action="store_true",
        help="meta.shops_priority の P-town 対応店すべて",
    )
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--no-save", action="store_true", help="SQLite に保存しない")
    return parser


def _shop_has_machine_data(shop) -> bool:
    return shop.machine_data_backend in {"ptown", "papimo"}


def _priority_shops(config, *, machine_key: str | None = None) -> list[str]:
    from slot_analyzer.hyena_rules import load_hyena_rules
    import yaml

    cfg = load_hyena_rules()
    keys = list((cfg.get("meta") or {}).get("shops_priority") or [])
    if machine_key == "sao2_online2":
        articles_path = PROJECT_ROOT / "config" / "hyena" / "articles_sao2.yaml"
        if articles_path.exists():
            articles_cfg = yaml.safe_load(articles_path.read_text(encoding="utf-8")) or {}
            sao2_shops = (articles_cfg.get("notes") or {}).get("shops_with_data") or []
            keys = list(dict.fromkeys([*sao2_shops, *keys]))
    eligible: list[str] = []
    for key in keys:
        shop = config.shops.get(key)
        if shop is None:
            continue
        if not _shop_has_machine_data(shop):
            continue
        eligible.append(key)
    return eligible


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()

    if args.all_shops:
        shop_keys = _priority_shops(config, machine_key=args.machine)
    else:
        shop_keys = [args.shop]

    if not shop_keys:
        print("No eligible shops", file=sys.stderr)
        return 1

    exit_code = 0
    for key in shop_keys:
        shop = config.shops.get(key)
        if shop is None:
            print(f"Unknown shop: {key}", file=sys.stderr)
            exit_code = 1
            continue
        print(f"\n=== {shop.name} ({key}) ===", flush=True)
        try:
            details = fetch_god_machine_details(
                config,
                shop,
                machine_key=args.machine,
                headless=args.headless,
                workers=args.workers,
                save_sqlite=not args.no_save,
            )
            proxy = sum(1 for r in details.values() if r.prev_at_payout_proxy)
            print(f"done: {len(details)} machines, hist proxy on {proxy}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"failed: {exc}", file=sys.stderr, flush=True)
            exit_code = 1

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
