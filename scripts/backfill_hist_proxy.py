#!/usr/bin/env python3
"""Hist proxy が薄い店から detail 再取得（CZ/AT/REG 列を優先で埋める）.

P'sCUBE 店は CDP Chrome 経由、PAPIMO 店は browser 経由（履歴公開時のみ有効）。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

PYTHON = sys.executable

from slot_analyzer.config import load_config, load_shop_rollout
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Hist proxy 優先 detail 再取得")
    p.add_argument("--shop", action="append", default=[], help="対象店（複数可）")
    p.add_argument("--days", type=int, default=8, help="直近日数")
    p.add_argument("--max-shops", type=int, default=2, help="1回で回す最大店数")
    p.add_argument("--max-tables", type=int, default=40, help="店あたり最大台数")
    p.add_argument("--cdp", default="http://127.0.0.1:9222")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    return p


def _ensure_pscube_cdp(cdp: str) -> bool:
    script = PROJECT_ROOT / "scripts" / "ensure_pscube_cdp.ps1"
    if not script.exists():
        return False
    port = cdp.rsplit(":", 1)[-1].rstrip("/")
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-Port",
            str(port),
        ],
        cwd=PROJECT_ROOT,
        check=False,
    )
    return completed.returncode == 0


def _fetch_shop(
    shop_key: str,
    *,
    days: int,
    max_tables: int,
    cdp: str,
    headless: bool,
) -> int:
    config = load_config()
    shop = config.shops.get(shop_key)
    if shop is None:
        print(f"unknown shop: {shop_key}", flush=True)
        return 1

    backend = shop.machine_data_backend
    if backend == "papimo":
        detail_args = [
            PYTHON,
            "scripts/fetch_amuse_browser.py",
            "--shop",
            shop_key,
            "--days",
            str(days),
            "--skip-slump",
            "--skip-schedule",
        ]
        print(
            f"{shop_key}: PAPIMO browser fetch (履歴非公開店は proxy 増えない)",
            flush=True,
        )
    elif shop.ptown and shop.ptown.pscube_uid:
        if not _ensure_pscube_cdp(cdp):
            print(f"{shop_key}: CDP ensure failed ({cdp})", flush=True)
            return 1
        detail_args = [
            PYTHON,
            "scripts/fetch_ptown_detail_cdp.py",
            "--shop",
            shop_key,
            "--cdp",
            cdp,
            "--stale-proxy",
            "--stale-proxy-limit",
            str(max_tables),
            "--recent-days",
            str(days),
            "--max-tables",
            str(max_tables),
        ]
        print(f"{shop_key}: P'sCUBE CDP fetch ({cdp})", flush=True)
    else:
        detail_args = [
            PYTHON,
            "scripts/fetch_ptown_detail.py",
            "--shop",
            shop_key,
            "--stale-proxy",
            "--stale-proxy-limit",
            str(max_tables),
            "--recent-days",
            str(days),
        ]
        if headless:
            detail_args.append("--headless")
        print(f"{shop_key}: Playwright detail fetch", flush=True)

    completed = subprocess.run(detail_args, cwd=PROJECT_ROOT, check=False)
    enrich_args = [PYTHON, "scripts/enrich_data.py", "--shop", shop_key]
    subprocess.run(enrich_args, cwd=PROJECT_ROOT, check=False)
    return completed.returncode


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    store = SqliteStore(config.storage.sqlite_path)

    shops = list(args.shop)
    if not shops:
        rollout = load_shop_rollout()
        shops = list(rollout.get("daily_fetch") or [])

    ranked = store.rank_shops_for_hist_proxy_backfill(shops, day_count=args.days)
    if not ranked:
        print("No shops with detail rows to backfill.", flush=True)
        return 0

    print("Hist proxy gap ranking:", flush=True)
    for shop_key, stats in ranked:
        detail = stats["detail_rows"]
        cz = stats["cz_hit"]
        at = stats["at_hit"]
        pct = round(100.0 * (cz + at) / max(1, detail * 2), 1)
        print(
            f"  {shop_key}: detail={detail} CZ={cz} AT={at} fill={pct}%",
            flush=True,
        )

    targets = ranked[: max(1, args.max_shops)]
    exit_code = 0
    for shop_key, stats in targets:
        stale = store.load_stale_hist_proxy_dai(
            shop_key, day_count=args.days, limit=args.max_tables
        )
        if not stale:
            print(f"{shop_key}: stale proxy dai none (skip)", flush=True)
            continue
        print(
            f"{shop_key}: backfill {len(stale)} dai (detail={stats['detail_rows']})",
            flush=True,
        )
        if args.dry_run:
            preview = ", ".join(stale[:8])
            suffix = " ..." if len(stale) > 8 else ""
            print(f"  dai: {preview}{suffix}", flush=True)
            continue

        exit_code = max(
            exit_code,
            _fetch_shop(
                shop_key,
                days=args.days,
                max_tables=args.max_tables,
                cdp=args.cdp,
                headless=args.headless,
            ),
        )
        time.sleep(3)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
