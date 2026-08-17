#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import traceback
from datetime import date, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
PYTHON = sys.executable
os.environ["SLOT_ANALYZER_BROWSER_ROLE"] = "daily"

from slot_analyzer.config import load_config
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="日次データ取得パイプライン")
    parser.add_argument("--shop", default="super_dome_shinhorikawa")
    parser.add_argument("--days", type=int, default=8, help="ぱちタウン取得日数")
    parser.add_argument(
        "--skip-today",
        action="store_true",
        help="当日を除き、昨日以前だけ取得する",
    )
    parser.add_argument("--workers", type=int, default=3, help="詳細取得の並列数")
    parser.add_argument(
        "--headless",
        action="store_true",
        help="詳細/一覧ブラウザ経路をヘッドレスで実行（CF時は失敗しやすい）",
    )
    parser.add_argument(
        "--browser-listing",
        action="store_true",
        help="ぱちタウン一覧を最初からPlaywrightで取得する",
    )
    parser.add_argument("--skip-minrepo", action="store_true")
    parser.add_argument("--skip-ptown", action="store_true")
    parser.add_argument(
        "--skip-schedule",
        action="store_true",
        help="来店情報取得（ぱちタウン/X）をスキップ",
    )
    parser.add_argument("--skip-detail", action="store_true")
    parser.add_argument("--skip-enrich", action="store_true")
    return parser


def run_step(label: str, args: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    completed = subprocess.run(args, cwd=PROJECT_ROOT, check=False)
    if completed.returncode != 0:
        print(f"{label} failed with exit code {completed.returncode}", file=sys.stderr)
    return completed.returncode


def run_aux_step(label: str, args: list[str]) -> int:
    """レポート・来店・予測など。失敗しても台データ取得は止めない。"""
    try:
        code = run_step(label, args)
        if code != 0:
            print(f"{label}: 失敗しましたが台データ取得は継続 (exit={code})", flush=True)
        return code
    except Exception as exc:
        print(f"{label}: 例外を無視して継続: {exc}", flush=True)
        traceback.print_exc()
        return 1


def unlock_profile() -> None:
    unlock = PROJECT_ROOT / "scripts" / "unlock_playwright_profile.py"
    if unlock.exists():
        subprocess.run([PYTHON, str(unlock)], cwd=PROJECT_ROOT, check=False)
        time.sleep(2)


def _cdp_url() -> str:
    return (os.environ.get("PSCUBE_CDP_URL") or "").strip()


def run_ptown_detail(
    *,
    shop_key: str,
    workers: int,
    days: int,
    headless: bool,
    business_date: str | None = None,
) -> int:
    """P'sCUBE 台詳細。CDP があれば優先（CF耐性が高い）。"""
    unlock_profile()
    cdp = _cdp_url()
    if cdp:
        detail_args = [
            PYTHON,
            "scripts/fetch_ptown_detail_cdp.py",
            "--shop",
            shop_key,
            "--cdp",
            cdp,
        ]
        if business_date:
            detail_args.extend(["--date", business_date])
            label = f"ぱちタウン詳細取得 CDP ({business_date})"
        else:
            detail_args.extend(["--recent-days", str(days)])
            label = "ぱちタウン詳細取得 CDP"
        code = run_step(label, detail_args)
        if code == 0:
            return 0
        print(f"{label}: failed (exit={code}); fallback to profile Chrome...", flush=True)

    detail_args = [
        PYTHON,
        "scripts/fetch_ptown_detail.py",
        "--shop",
        shop_key,
        "--workers",
        str(workers),
    ]
    if business_date:
        detail_args.extend(["--date", business_date])
        label = f"ぱちタウン詳細取得 ({business_date})"
    else:
        detail_args.extend(["--recent-days", str(days)])
        label = "ぱちタウン詳細取得"
    if headless:
        detail_args.append("--headless")

    code = run_step(label, detail_args)
    if code == 0:
        return 0

    print(f"{label}: retry after unlock...", flush=True)
    unlock_profile()
    time.sleep(3)
    return run_step(f"{label} (retry)", detail_args)


def backfill_missing_detail_dates(
    *,
    shop_key: str,
    days: int,
    workers: int,
    headless: bool,
    skip_today: bool = False,
) -> int:
    """一覧だけある日付の詳細欠けを、日付指定で埋め直す。"""
    config = load_config()
    store = SqliteStore(config.storage.sqlite_path)
    exit_code = 0
    start_offset = 1 if skip_today else 0
    for offset in range(start_offset, start_offset + max(1, days)):
        business_date = (date.today() - timedelta(days=offset)).isoformat()
        missing = store.load_missing_detail_dai_for_date(shop_key, business_date)
        if not missing:
            continue
        print(
            f"詳細欠けバックフィル: {business_date} / {len(missing)} 台",
            flush=True,
        )
        exit_code = max(
            exit_code,
            run_ptown_detail(
                shop_key=shop_key,
                workers=workers,
                days=days,
                headless=headless,
                business_date=business_date,
            ),
        )
    return exit_code


def main() -> int:
    args = build_parser().parse_args()
    machine_exit = 0
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop key: {args.shop}", file=sys.stderr)
        return 1
    has_machine_data = shop.machine_data_backend is not None
    is_papimo = shop.machine_data_backend == "papimo"

    if not args.skip_minrepo:
        run_aux_step(
            "みんレポ取得",
            [PYTHON, "scripts/fetch_minrepo.py", "--shop", args.shop],
        )

    # 台別データ本線。ここが落ちても後続店のため例外は外へ出さない。
    try:
        if is_papimo and not (args.skip_ptown and args.skip_detail):
            papimo_args = [
                PYTHON,
                "scripts/fetch_amuse_full.py",
                "--shop",
                args.shop,
                "--days",
                str(args.days),
                "--skip-schedule",
                "--skip-enrich",
            ]
            if args.skip_today:
                papimo_args.append("--skip-today")
            if args.skip_ptown:
                papimo_args.append("--skip-listing")
            if args.skip_detail:
                papimo_args.append("--skip-detail")
                papimo_args.append("--skip-slump")
            machine_exit = max(
                machine_exit,
                run_step("PAPIMO台データ取得", papimo_args),
            )
        else:
            if not args.skip_ptown:
                if has_machine_data:
                    unlock_profile()
                    ptown_args = [
                        PYTHON,
                        "scripts/fetch_ptown.py",
                        "--shop",
                        args.shop,
                        "--days",
                        str(args.days),
                    ]
                    if args.skip_today:
                        ptown_args.append("--skip-today")
                    if args.headless:
                        ptown_args.append("--headless")
                    if args.browser_listing:
                        ptown_args.append("--browser-listing")
                    machine_exit = max(
                        machine_exit,
                        run_step("ぱちタウン一覧取得", ptown_args),
                    )
                else:
                    print("\n=== ぱちタウン一覧取得 ===", flush=True)
                    print("台データバックエンド未設定のためスキップ", flush=True)

            if not args.skip_detail and has_machine_data:
                try:
                    machine_exit = max(
                        machine_exit,
                        run_ptown_detail(
                            shop_key=args.shop,
                            workers=args.workers,
                            days=args.days,
                            headless=args.headless,
                        ),
                    )
                except Exception as exc:
                    print(f"詳細取得で例外。欠け埋めは継続: {exc}", flush=True)
                    traceback.print_exc()
                    machine_exit = max(machine_exit, 1)
                try:
                    machine_exit = max(
                        machine_exit,
                        backfill_missing_detail_dates(
                            shop_key=args.shop,
                            days=args.days,
                            workers=args.workers,
                            headless=args.headless,
                            skip_today=args.skip_today,
                        ),
                    )
                except Exception as exc:
                    print(f"詳細バックフィルで例外。保存済みは残す: {exc}", flush=True)
                    traceback.print_exc()
                    machine_exit = max(machine_exit, 1)
            elif not args.skip_detail and not has_machine_data:
                print("\n=== ぱちタウン詳細取得 ===", flush=True)
                print("台データバックエンド未設定のためスキップ", flush=True)
    except Exception as exc:
        print(f"台データ取得で例外。保存済みは残して後続へ: {exc}", flush=True)
        traceback.print_exc()
        machine_exit = max(machine_exit, 1)

    if not args.skip_schedule:
        if not shop.has_visit_source:
            print("\n=== 来店情報 ===", flush=True)
            print("ptown / twitter 未設定のためスキップ", flush=True)
        else:
            run_aux_step(
                "来店情報（ぱちタウン/X）",
                [PYTHON, "scripts/fetch_visit_events.py", "--shop", args.shop],
            )

    if not args.skip_enrich:
        run_aux_step(
            "派生項目・CSV出力",
            [
                PYTHON,
                "scripts/enrich_data.py",
                "--shop",
                args.shop,
                "--enriched",
            ],
        )

    # 営業日（昨日）の詳細充足を最終チェック。薄い場合は非0で上位に再試行させる
    if has_machine_data and not args.skip_detail:
        store = SqliteStore(config.storage.sqlite_path)
        business = (date.today() - timedelta(days=1)).isoformat()
        missing = store.load_missing_detail_dai_for_date(args.shop, business)
        if missing:
            print(
                f"営業日 {business} の詳細不足: {len(missing)} 台 → exit=1 で再試行候補",
                flush=True,
            )
            machine_exit = max(machine_exit, 1)

    run_aux_step(
        "要因検証レポート",
        [
            PYTHON,
            "scripts/analyze_factors.py",
            "--shop",
            args.shop,
            "--output",
            f"data/reports/{args.shop}_factor_report.md",
        ],
    )

    if args.shop in {
        "super_dome_shinhorikawa",
        "entertainment_omega_teramachi",
        "amuse_kawaramachi_marutamachi",
    }:
        run_aux_step(
            "設定予測 自動採点",
            [
                PYTHON,
                "scripts/run_setting_pred_daily.py",
                "evening",
                "--no-notify",
            ],
        )

    return machine_exit


if __name__ == "__main__":
    raise SystemExit(main())
