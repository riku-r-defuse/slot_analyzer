#!/usr/bin/env python3
"""Amuse full pipeline with Chrome cookie warm for PAPIMO WAF."""
from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

PYTHON = sys.executable
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from slot_analyzer.config import load_config
from slot_analyzer.scrapers.papimo import PapimoScraper
from slot_analyzer.scrapers.papimo_slump import PapimoSlumpScraper
from slot_analyzer.storage.sqlite_store import SqliteStore


def warm_cookies(store_code: str, client) -> None:
    """PAPIMO WAF向けに cookie を温める。

    通常は一時プロファイル＋ヘッドレス。Human Verification や起動失敗時は
    共有 playwright_profile ＋有頭 Chrome にフォールバックする。
    """
    import shutil
    import tempfile
    import time

    url = f"https://papimo.jp/h/{store_code}/hit/top/"
    shared_profile = PROJECT_ROOT / "data" / "playwright_profile"
    cookies: list[dict] = []
    last_error: Exception | None = None

    attempts: list[tuple[Path, bool, bool]] = [
        # (profile_dir, headless, delete_after)
        (Path(tempfile.mkdtemp(prefix="papimo_warm_")), True, True),
        (Path(tempfile.mkdtemp(prefix="papimo_warm_")), True, True),
        (shared_profile, False, False),
    ]

    for index, (profile, headless, delete_after) in enumerate(attempts, start=1):
        profile.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as p:
                try:
                    context = p.chromium.launch_persistent_context(
                        user_data_dir=str(profile),
                        channel="chrome",
                        headless=headless,
                        locale="ja-JP",
                        viewport={"width": 1280, "height": 900},
                    )
                except Exception:
                    context = p.chromium.launch_persistent_context(
                        user_data_dir=str(profile),
                        headless=headless,
                        locale="ja-JP",
                        viewport={"width": 1280, "height": 900},
                    )
                try:
                    page = context.new_page()
                    mode = "headless" if headless else "headed"
                    print(f"[warm:{mode}] {url}", flush=True)
                    page.goto(url, wait_until="domcontentloaded", timeout=120000)
                    page.wait_for_timeout(3500 if headless else 5000)
                    html = page.content()
                    if "Human Verification" in html:
                        raise RuntimeError("PAPIMO Human Verification in browser")
                    cookies = context.cookies("https://papimo.jp")
                finally:
                    context.close()
            break
        except Exception as exc:
            last_error = exc
            print(f"[warm] retry {index}/{len(attempts)}: {exc}", flush=True)
            time.sleep(2 * index)
        finally:
            if delete_after:
                shutil.rmtree(profile, ignore_errors=True)
    else:
        raise RuntimeError(f"PAPIMO cookie warm failed: {last_error}")

    for cookie in cookies:
        client._session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie.get("domain") or ".papimo.jp",
            path=cookie.get("path") or "/",
        )
    print(f"[warm] injected {len(cookies)} cookies", flush=True)


def run_step(label: str, cmd: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    completed = subprocess.run(cmd, cwd=PROJECT_ROOT, check=False)
    if completed.returncode != 0:
        print(f"{label} failed: {completed.returncode}", file=sys.stderr)
    return completed.returncode


def load_table_numbers(db_path: Path, shop_key: str) -> list[str]:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT cd_dai
            FROM ptown_machine_daily
            WHERE shop_key = ?
            ORDER BY CAST(cd_dai AS INTEGER)
            """,
            (shop_key,),
        ).fetchall()
    return [r[0] for r in rows]


def load_absent_detail_dai(
    db_path: Path,
    shop_key: str,
    table_numbers: list[str],
    *,
    day_count: int,
) -> list[str]:
    """直近N日のうち、詳細行が無い台番を返す。"""
    if not table_numbers:
        return []
    dates = [
        (date.today() - timedelta(days=offset)).isoformat()
        for offset in range(max(1, day_count))
    ]
    placeholders = ",".join("?" for _ in dates)
    with sqlite3.connect(db_path) as conn:
        present = {
            str(row[0])
            for row in conn.execute(
                f"""
                SELECT DISTINCT cd_dai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                  AND date IN ({placeholders})
                  AND total_g IS NOT NULL
                """,
                (shop_key, *dates),
            ).fetchall()
        }
    # 直近全日に詳細がある台は除外。1日でも欠けていれば対象。
    # 「全日分の行が揃っている」判定は重いので、今日分が無い台を優先して拾う。
    today = date.today().isoformat()
    with sqlite3.connect(db_path) as conn:
        today_present = {
            str(row[0])
            for row in conn.execute(
                """
                SELECT cd_dai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                  AND date = ?
                  AND total_g IS NOT NULL
                """,
                (shop_key, today),
            ).fetchall()
        }
    absent = [dai for dai in table_numbers if dai not in today_present]
    # 保険: 今日はあっても直近窓で一度も詳細が無い台
    for dai in table_numbers:
        if dai not in present and dai not in absent:
            absent.append(dai)
    return absent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shop", default="amuse_kawaramachi_marutamachi")
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument(
        "--skip-today",
        action="store_true",
        help="当日(offset=0)を除き、昨日以前だけ取得する",
    )
    parser.add_argument("--skip-listing", action="store_true")
    parser.add_argument("--skip-detail", action="store_true")
    parser.add_argument("--skip-slump", action="store_true")
    parser.add_argument("--skip-schedule", action="store_true")
    parser.add_argument("--skip-enrich", action="store_true")
    args = parser.parse_args()

    config = load_config()
    shop = config.shops[args.shop]
    assert shop.papimo is not None
    store = SqliteStore(config.storage.sqlite_path)
    exit_code = 0
    day_offsets = tuple(range(max(1, min(args.days, shop.papimo.day_depth))))
    if args.skip_today:
        day_offsets = tuple(offset + 1 for offset in day_offsets)
        print(f"skip-today: day_offsets={day_offsets}", flush=True)

    if not args.skip_listing:
        print("\n=== PAPIMO一覧 ===", flush=True)
        scraper = PapimoScraper(config, shop)
        warm_cookies(shop.papimo.store_code, scraper._client)
        # 一覧: sort-data は直近3日、日付タブ形式は持ちメダル込みで最大4日前まで
        listing_offsets = tuple(o for o in day_offsets if o <= 4) or (0,)
        models = scraper.fetch_machine_models()
        print(
            f"機種 {len(models)} / 台数 {sum(len(m.table_numbers) for m in models)} "
            f"/ listing_days={listing_offsets}",
            flush=True,
        )
        records = scraper.fetch_machine_daily_records(
            models=models,
            day_offsets=listing_offsets,
        )
        print(f"machine-day records: {len(records)}", flush=True)
        islands = store.sync_islands_from_machine_models(shop.key, models)
        saved = store.save_machine_daily_records(records)
        store.refresh_derived_fields(shop.key)
        csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
        store.export_machine_daily_csv(shop.key, csv_path)
        print(f"saved={saved} islands={islands} csv={csv_path}", flush=True)

    if not args.skip_detail:
        print("\n=== PAPIMO詳細 ===", flush=True)
        scraper = PapimoScraper(config, shop)
        warm_cookies(shop.papimo.store_code, scraper._client)
        table_numbers = load_table_numbers(config.storage.sqlite_path, shop.key)
        if not table_numbers:
            table_numbers = scraper.list_table_numbers()
        missing = set(
            store.load_missing_detail_dai_for_recent_days(shop.key, args.days)
        )
        # 一覧が欠けて行が無い日でも、既知台番は詳細ページから埋める。
        absent = set(
            load_absent_detail_dai(
                config.storage.sqlite_path,
                shop.key,
                table_numbers,
                day_count=max(1, min(args.days, shop.papimo.day_depth)),
            )
        )
        targets = [d for d in table_numbers if d in missing or d in absent]
        print(
            f"詳細対象: {len(targets)} / {len(table_numbers)} "
            f"(missing={len(missing)} absent={len(absent)}) days={day_offsets}",
            flush=True,
        )
        saved_total = 0

        def on_table(recs):
            nonlocal saved_total
            saved_total += store.save_detail_records(recs)
            if saved_total % 30 == 0 or saved_total <= 3:
                print(f"  detail progress saved_rows≈{saved_total}", flush=True)

        # 長時間対策: 20台ごとに cookie 再温存
        chunk = 20
        all_records = []
        for start in range(0, len(targets), chunk):
            batch = targets[start : start + chunk]
            print(
                f"  detail batch {start + 1}-{start + len(batch)} / {len(targets)}",
                flush=True,
            )
            if start > 0:
                warm_cookies(shop.papimo.store_code, scraper._client)
            batch_records: list = []
            for attempt in range(3):
                try:
                    batch_records = scraper.fetch_detail_records(
                        table_numbers=batch,
                        on_table=on_table,
                        day_offsets=day_offsets,
                    )
                    break
                except Exception as exc:
                    msg = str(exc)
                    if attempt >= 2 or ("405" not in msg and "403" not in msg and "429" not in msg):
                        raise
                    print(f"  detail batch retry {attempt + 1}/3 after {exc}", flush=True)
                    warm_cookies(shop.papimo.store_code, scraper._client)
            all_records.extend(batch_records)
        records = all_records
        store.refresh_derived_fields(shop.key)
        store.refresh_setting_scores(shop.key)
        csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
        enriched = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
        store.export_machine_daily_csv(shop.key, csv_path)
        store.export_enriched_machine_daily_csv(shop.key, enriched)
        print(
            f"detail fetched={len(records)} saved={saved_total} enriched={enriched}",
            flush=True,
        )

    if not args.skip_slump:
        print("\n=== PAPIMO差枚 ===", flush=True)
        slump = PapimoSlumpScraper(config, shop)
        warm_cookies(shop.papimo.store_code, slump._client)

        with sqlite3.connect(config.storage.sqlite_path) as conn:
            row = conn.execute(
                "SELECT MIN(date), MAX(date) FROM ptown_machine_daily WHERE shop_key = ?",
                (shop.key,),
            ).fetchone()
        if row and row[1]:
            max_date = date.fromisoformat(row[1])
            min_stored = date.fromisoformat(row[0])
            window_start = max_date - timedelta(days=max(args.days, 1) - 1)
            min_date = max(min_stored, window_start).isoformat()
        else:
            min_date = (date.today() - timedelta(days=max(args.days, 1) - 1)).isoformat()

        targets = store.load_missing_slump_diff_rows(shop.key, min_date=min_date)
        print(f"差枚対象: {len(targets)} 件 (min_date={min_date})", flush=True)
        saved = failed = 0
        for index, row in enumerate(targets, start=1):
            business_date = date.fromisoformat(row["date"])
            try:
                diff = slump.fetch_diff_coins(
                    cd_dai=row["cd_dai"],
                    cd_kisyu=row["cd_kisyu"],
                    business_date=business_date,
                )
            except Exception as exc:
                failed += 1
                print(f"[{index}/{len(targets)}] ERROR {exc}", flush=True)
                continue
            if diff is None:
                failed += 1
                continue
            store.update_diff_coins(
                shop_key=row["shop_key"],
                business_date=row["date"],
                cd_dai=row["cd_dai"],
                diff_coins=diff,
            )
            saved += 1
            if index <= 5 or index % 50 == 0 or index == len(targets):
                print(
                    f"[{index}/{len(targets)}] {row['date']} dai={row['cd_dai']} diff={diff}",
                    flush=True,
                )
        store.refresh_papimo_computed_fields(shop.key)
        store.refresh_derived_fields(shop.key)
        store.refresh_setting_scores(shop.key)
        enriched = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
        store.export_enriched_machine_daily_csv(shop.key, enriched)
        print(f"slump saved={saved} failed={failed}", flush=True)

    if not args.skip_schedule:
        exit_code = max(
            exit_code,
            run_step(
                "ぱちタウン来店情報",
                [PYTHON, "scripts/fetch_ptown_schedule.py", "--shop", args.shop],
            ),
        )

    if not args.skip_enrich:
        exit_code = max(
            exit_code,
            run_step(
                "派生項目・CSV出力",
                [PYTHON, "scripts/enrich_data.py", "--shop", args.shop, "--enriched"],
            ),
        )
        exit_code = max(
            exit_code,
            run_step(
                "要因検証レポート",
                [
                    PYTHON,
                    "scripts/analyze_factors.py",
                    "--shop",
                    args.shop,
                    "--output",
                    f"data/reports/{args.shop}_factor_report.md",
                ],
            ),
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
