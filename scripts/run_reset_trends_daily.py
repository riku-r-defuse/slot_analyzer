#!/usr/bin/env python3
"""日次: リセ傾向レポート + Hist 傾向 + proxy 優先 backfill.

fetch/enrich 後に run_daily_all.ps1 から呼ぶ。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

PYTHON = sys.executable

from slot_analyzer.config import load_shop_rollout
from slot_analyzer.reset_hist_trends import run_trend_report
from slot_analyzer.reset_trend_summary import run_trend_summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="日次リセ傾向レポート")
    p.add_argument("--days", type=int, default=28, help="集計日数")
    p.add_argument("--shop", action="append", default=[], help="対象店（複数可）")
    p.add_argument("--skip-hist", action="store_true", help="Hist 傾向レポートをスキップ")
    p.add_argument("--skip-summary", action="store_true", help="店×曜日サマリーをスキップ")
    p.add_argument(
        "--skip-proxy-backfill",
        action="store_true",
        help="Hist proxy 再取得をスキップ",
    )
    p.add_argument("--max-backfill-shops", type=int, default=2)
    p.add_argument("--max-backfill-tables", type=int, default=40)
    p.add_argument("--headless", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    shops = list(args.shop)
    if not shops:
        rollout = load_shop_rollout()
        shops = list(rollout.get("daily_fetch") or [])

    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=max(1, args.days - 1))
    exit_code = 0

    if not args.skip_summary:
        _, stamped, latest = run_trend_summary(
            days=args.days,
            start=start,
            end=end,
            shop_keys=shops or None,
        )
        print(f"Reset trend summary: {stamped}", flush=True)
        print(f"  latest: {latest}", flush=True)

    if not args.skip_hist:
        _, stamped, latest = run_trend_report(
            days=args.days,
            start=start,
            end=end,
            shop_keys=shops or None,
        )
        print(f"Reset hist trends: {stamped}", flush=True)
        print(f"  latest: {latest}", flush=True)
        progress_latest = (
            PROJECT_ROOT / "data" / "reports" / "reset_machine_progress_latest.md"
        )
        if progress_latest.exists():
            print(f"Reset machine progress: {progress_latest}", flush=True)

    if not args.skip_proxy_backfill:
        backfill_args = [
            PYTHON,
            "scripts/backfill_hist_proxy.py",
            "--days",
            str(min(14, args.days)),
            "--max-shops",
            str(args.max_backfill_shops),
            "--max-tables",
            str(args.max_backfill_tables),
        ]
        for shop in shops:
            backfill_args.extend(["--shop", shop])
        if args.headless:
            backfill_args.append("--headless")
        completed = subprocess.run(backfill_args, cwd=PROJECT_ROOT, check=False)
        if completed.returncode != 0:
            print(
                f"Hist proxy backfill exited {completed.returncode} (best-effort)",
                flush=True,
            )
            exit_code = max(exit_code, completed.returncode)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
