#!/usr/bin/env python3
"""pscube_uid を検証して shops.yaml に反映し、日次パイプラインを実行する。"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
SHOPS_YAML = PROJECT_ROOT / "config" / "shops.yaml"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from curl_cffi import requests as cr
from slot_analyzer.config import ShopConfig, load_config
from slot_analyzer.parsers.ptown_parser import parse_machine_index
from slot_analyzer.pscube_client import build_pscube_urls

PYTHON = sys.executable


def normalize_uid(raw: str) -> str:
    uid = raw.strip().lower()
    match = re.search(r"(c[a-z0-9]{6,7})", uid)
    if not match:
        raise ValueError(f"pscube_uid の形式が不正です: {raw!r}")
    return match.group(1)


def _allowed_bais(shop: ShopConfig) -> tuple[float, ...]:
    if shop.ptown is None:
        return (21.7,)
    return shop.ptown.allowed_bai or (21.7,)


def _matches_allowed_bai(bai: float, allowed: tuple[float, ...]) -> bool:
    return any(abs(bai - target) < 0.2 for target in allowed)


def min_slot_models(shop: ShopConfig) -> int:
    """店舗規模に応じた最低機種数。誤った別店 UID を弾く。"""
    if shop.slot_count >= 250:
        return 30
    if shop.slot_count >= 180:
        return 20
    return 10


def verify_uid(uid: str, shop: ShopConfig) -> dict:
    if shop.ptown is None:
        raise ValueError(f"{shop.key} has no ptown configuration")

    shop_url = shop.ptown.shop_url.rstrip("/")
    if not shop_url.endswith("/jackpot"):
        referer = f"{shop_url}/jackpot"
    else:
        referer = shop_url
        shop_url = shop_url.removesuffix("/jackpot")

    session = cr.Session(impersonate="chrome120")
    session.get(shop_url, timeout=20)
    response = session.get(
        build_pscube_urls(uid)["machine_index"],
        headers={
            "Referer": referer,
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=20,
    )
    response.raise_for_status()
    models = parse_machine_index(response.json())
    if not models:
        raise ValueError(f"{uid} から機種一覧が取得できませんでした")

    allowed = _allowed_bais(shop)
    bais = sorted({round(m.bai, 2) for m in models})
    slot_models = [m for m in models if _matches_allowed_bai(m.bai, allowed)]
    return {
        "uid": uid,
        "total": len(models),
        "slot_count": len(slot_models),
        "bais": bais,
        "sample_names": [m.machine_name for m in slot_models[:5]],
    }


def update_shops_yaml(uid: str, shop: ShopConfig) -> None:
    if shop.ptown is None:
        raise ValueError(f"{shop.key} has no ptown configuration")

    text = SHOPS_YAML.read_text(encoding="utf-8")
    shop_id = shop.ptown.shop_id
    shop_url = shop.ptown.shop_url.rstrip("/")
    shop_url_escaped = re.escape(shop_url)
    pattern = re.compile(
        rf"(  {re.escape(shop.key)}:.*?      ptown:\n"
        rf"(?:        #.*\n)*"
        rf"        shop_url: ){shop_url_escaped}(?:/jackpot)?\n"
        rf"(        shop_id: {shop_id}\n)"
        rf"(?:        pscube_uid: [^\n]+\n)?",
        re.DOTALL,
    )
    replacement = rf"\1{shop_url}\n\2        pscube_uid: {uid}\n"
    new_text, count = pattern.subn(replacement, text, count=1)
    if count != 1:
        raise RuntimeError(f"{shop.key} の ptown 設定を更新できませんでした")
    SHOPS_YAML.write_text(new_text, encoding="utf-8")


def run_step(label: str, args: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    completed = subprocess.run(args, cwd=PROJECT_ROOT, check=False)
    if completed.returncode != 0:
        print(f"{label} failed (exit {completed.returncode})", file=sys.stderr)
    return completed.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="pscube_uid を有効化してデータ取得する")
    parser.add_argument("--shop", required=True, help="店舗キー (例: entertainment_omega_teramachi)")
    parser.add_argument("uid", help="pscube_uid (例: c712101)")
    parser.add_argument("--verify-only", action="store_true", help="検証のみ")
    parser.add_argument("--skip-fetch", action="store_true", help="shops.yaml 更新のみ")
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument("--workers", type=int, default=3)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop: {args.shop}", file=sys.stderr)
        return 1

    uid = normalize_uid(args.uid)
    threshold = min_slot_models(shop)

    print(f"店舗: {shop.name} ({shop.key})", flush=True)
    print(f"検証中: {uid}", flush=True)
    info = verify_uid(uid, shop)
    print(f"  機種数: {info['total']}")
    print(f"  対象貸玉台: {info['slot_count']}")
    print(f"  貸玉: {info['bais']}")
    print(f"  サンプル: {info['sample_names']}")

    if info["slot_count"] < threshold:
        print(
            f"\n警告: 対象貸玉の機種が {info['slot_count']} (<{threshold})。"
            "別店のUIDの可能性があります。",
            file=sys.stderr,
        )
        return 1

    if args.verify_only:
        print("\n検証OK（--verify-only のため終了）")
        return 0

    update_shops_yaml(uid, shop)
    print(f"\n更新しました: {SHOPS_YAML}")

    if args.skip_fetch:
        return 0

    exit_code = 0
    exit_code = max(
        exit_code,
        run_step(
            "ぱちタウン一覧取得",
            [
                PYTHON,
                "scripts/fetch_ptown.py",
                "--shop",
                shop.key,
                "--days",
                str(args.days),
            ],
        ),
    )
    exit_code = max(
        exit_code,
        run_step(
            "ぱちタウン詳細取得",
            [
                PYTHON,
                "scripts/fetch_ptown_detail.py",
                "--shop",
                shop.key,
                "--workers",
                str(args.workers),
                "--recent-days",
                str(args.days),
            ],
        ),
    )
    exit_code = max(
        exit_code,
        run_step(
            "詳細穴埋め",
            [
                PYTHON,
                "scripts/backfill_gaps.py",
                "--shop",
                shop.key,
                "--workers",
                str(args.workers),
            ],
        ),
    )
    exit_code = max(
        exit_code,
        run_step(
            "派生項目・CSV出力",
            [
                PYTHON,
                "scripts/enrich_data.py",
                "--shop",
                shop.key,
                "--enriched",
            ],
        ),
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
