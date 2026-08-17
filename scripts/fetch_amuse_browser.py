#!/usr/bin/env python3
"""Fetch Amuse PAPIMO detail/slump via Playwright request API (avoids curl hang)."""
from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PYTHON = sys.executable

from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.config import load_config
from slot_analyzer.parsers.papimo_parser import (
    parse_dai_detail_record_for_date,
    parse_dai_detail_records,
    parse_reference_date,
)
from slot_analyzer.parsers.papimo_slump_parser import parse_slump_png_diff
from slot_analyzer.storage.sqlite_store import SqliteStore


class BrowserPapimoClient:
    def __init__(self, store_code: str, interval_sec: float = 1.0) -> None:
        self.store_code = store_code
        self.interval_sec = interval_sec
        self._last = 0.0
        self._playwright = None
        self._context = None
        self._requests = 0

    def __enter__(self):
        self._playwright = sync_playwright().start()
        self._open_context()
        return self

    def __exit__(self, *args):
        self._close_context()
        if self._playwright is not None:
            self._playwright.stop()

    def _open_context(self) -> None:
        profile = playwright_profile_dir()
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            channel="chrome",
            headless=True,
            locale="ja-JP",
            viewport={"width": 1280, "height": 900},
        )
        page = self._context.new_page()
        page.goto(
            f"https://papimo.jp/h/{self.store_code}/hit/top/",
            wait_until="domcontentloaded",
            timeout=90000,
        )
        page.wait_for_timeout(1000)
        if "Human Verification" in page.content():
            raise RuntimeError("PAPIMO Human Verification")
        page.close()
        self._requests = 0
        print("[browser] warmed", flush=True)

    def _close_context(self) -> None:
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None

    def refresh(self) -> None:
        print("[browser] refresh context", flush=True)
        self._close_context()
        time.sleep(1.0)
        self._open_context()

    def _wait(self) -> None:
        elapsed = time.monotonic() - self._last
        if elapsed < self.interval_sec:
            time.sleep(self.interval_sec - elapsed)

    def get_text(self, url: str) -> str:
        self._wait()
        try:
            resp = self._context.request.get(url, timeout=45000)
        except Exception:
            self.refresh()
            self._wait()
            resp = self._context.request.get(url, timeout=45000)
        self._last = time.monotonic()
        self._requests += 1
        if self._requests >= 80:
            self.refresh()
        if resp.status >= 400:
            raise RuntimeError(f"HTTP {resp.status} for {url}")
        return resp.text()

    def get_bytes(self, url: str, referer: str) -> bytes:
        self._wait()
        try:
            resp = self._context.request.get(
                url,
                timeout=45000,
                headers={"Referer": referer},
            )
        except Exception:
            self.refresh()
            self._wait()
            resp = self._context.request.get(
                url,
                timeout=45000,
                headers={"Referer": referer},
            )
        self._last = time.monotonic()
        self._requests += 1
        if self._requests >= 80:
            self.refresh()
        if resp.status >= 400:
            raise RuntimeError(f"HTTP {resp.status} for {url}")
        return resp.body()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shop", default="amuse_kawaramachi_marutamachi")
    parser.add_argument("--days", type=int, default=8)
    parser.add_argument("--skip-detail", action="store_true")
    parser.add_argument("--skip-slump", action="store_true")
    parser.add_argument("--skip-schedule", action="store_true")
    parser.add_argument("--skip-enrich", action="store_true")
    args = parser.parse_args()

    config = load_config()
    shop = config.shops[args.shop]
    assert shop.papimo is not None
    store = SqliteStore(config.storage.sqlite_path)
    day_offsets = tuple(range(max(1, min(args.days, shop.papimo.day_depth))))
    code = shop.papimo.store_code
    bai = shop.papimo.rates[0].bai
    exit_code = 0

    with BrowserPapimoClient(code) as client:
        if not args.skip_detail:
            print("\n=== PAPIMO詳細 (browser) ===", flush=True)
            missing = store.load_missing_detail_dai_for_recent_days(shop.key, args.days)
            print(f"詳細対象: {len(missing)} days={day_offsets}", flush=True)
            saved_total = 0
            reference_date: date | None = None
            recent = tuple(o for o in day_offsets if o < 3)
            historical = tuple(o for o in day_offsets if o >= 3)

            for i, cd_dai in enumerate(missing, start=1):
                table_records = []
                view_url = f"https://papimo.jp/h/{code}/hit/view/{cd_dai}"
                try:
                    if recent:
                        html = client.get_text(view_url)
                        reference_date = parse_reference_date(html, fallback=reference_date)
                        table_records.extend(
                            parse_dai_detail_records(
                                html,
                                shop_key=shop.key,
                                cd_dai=cd_dai,
                                bai=bai,
                                reference_date=reference_date,
                                day_offsets=recent,
                            )
                        )
                    if historical:
                        anchor = reference_date or date.today()
                        for offset in historical:
                            business_date = anchor - timedelta(days=offset)
                            html = client.get_text(
                                f"{view_url}/{business_date.strftime('%Y%m%d')}"
                            )
                            rec = parse_dai_detail_record_for_date(
                                html,
                                shop_key=shop.key,
                                cd_dai=cd_dai,
                                bai=bai,
                                business_date=business_date,
                            )
                            if rec is not None:
                                table_records.append(rec)
                except Exception as exc:
                    print(f"[{i}/{len(missing)}] dai={cd_dai} ERROR {exc}", flush=True)
                    continue

                if table_records:
                    saved_total += store.save_detail_records(table_records)
                if i <= 3 or i % 20 == 0 or i == len(missing):
                    print(
                        f"[{i}/{len(missing)}] dai={cd_dai} rows={len(table_records)} saved={saved_total}",
                        flush=True,
                    )

            store.refresh_derived_fields(shop.key)
            store.refresh_setting_scores(shop.key)
            enriched = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
            store.export_machine_daily_csv(
                shop.key, config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
            )
            store.export_enriched_machine_daily_csv(shop.key, enriched)
            print(f"detail done saved={saved_total}", flush=True)

        if not args.skip_slump:
            print("\n=== PAPIMO差枚 (browser) ===", flush=True)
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
                min_date = (date.today() - timedelta(days=args.days - 1)).isoformat()

            targets = store.load_missing_slump_diff_rows(shop.key, min_date=min_date)
            print(f"差枚対象: {len(targets)} min_date={min_date}", flush=True)
            saved = failed = 0
            for index, row in enumerate(targets, start=1):
                business_date = date.fromisoformat(row["date"])
                url = (
                    f"https://papimo.jp/h/slp/{code}/{row['cd_dai']}/{row['cd_kisyu']}/"
                    f"{business_date.strftime('%Y%m%d')}/43/0/18.png"
                )
                referer = f"https://papimo.jp/h/{code}/hit/view/{row['cd_dai']}"
                try:
                    content = client.get_bytes(url, referer=referer)
                    diff = parse_slump_png_diff(content)
                except Exception as exc:
                    failed += 1
                    if failed <= 5 or index % 50 == 0:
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
                if index <= 5 or index % 40 == 0 or index == len(targets):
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
        print("\n=== ぱちタウン来店情報 ===", flush=True)
        exit_code = max(
            exit_code,
            subprocess.run(
                [PYTHON, "scripts/fetch_ptown_schedule.py", "--shop", args.shop],
                cwd=PROJECT_ROOT,
            ).returncode,
        )

    if not args.skip_enrich:
        print("\n=== enrich / factor ===", flush=True)
        exit_code = max(
            exit_code,
            subprocess.run(
                [PYTHON, "scripts/enrich_data.py", "--shop", args.shop, "--enriched"],
                cwd=PROJECT_ROOT,
            ).returncode,
        )
        exit_code = max(
            exit_code,
            subprocess.run(
                [
                    PYTHON,
                    "scripts/analyze_factors.py",
                    "--shop",
                    args.shop,
                    "--output",
                    f"data/reports/{args.shop}_factor_report.md",
                ],
                cwd=PROJECT_ROOT,
            ).returncode,
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
