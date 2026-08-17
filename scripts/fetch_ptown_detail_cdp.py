# -*- coding: utf-8 -*-
"""CDP Chrome で台詳細(m06)を取得して保存する."""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from playwright.sync_api import sync_playwright

from slot_analyzer.browser.pscube_browser import build_v06_url
from slot_analyzer.config import load_config
from slot_analyzer.parsers.ptown_detail_parser import parse_m06_detail
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.pscube_warm import fetch_json_via_page, wait_challenge, is_challenge_title, pick_ready_pscube_page
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="CDP経由で台詳細取得")
    p.add_argument("--shop", default="super_dome_shinhorikawa")
    p.add_argument("--cdp", default="http://127.0.0.1:9222")
    p.add_argument("--recent-days", type=int, default=1)
    p.add_argument("--force", action="store_true")
    p.add_argument("--max-tables", type=int, default=None)
    p.add_argument("--date", default=None, help="YYYY-MM-DD")
    p.add_argument(
        "--stale-proxy",
        action="store_true",
        help="detail 済みだが Hist proxy 全欠落の台を再取得",
    )
    p.add_argument("--stale-proxy-limit", type=int, default=40)
    p.add_argument(
        "--dai",
        action="append",
        default=[],
        help="台番号を指定（複数可）。指定時は --force 相当でその台だけ取得",
    )
    return p


def _table_numbers(db: Path, shop_key: str) -> list[str]:
    with sqlite3.connect(db) as conn:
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


def _m06_url(pscube_uid: str, cd_dai: str) -> str:
    return (
        "https://www.pscube.jp/dedamajyoho-P-townDMMpachi/"
        f"{pscube_uid}/cgi-bin/nc-m06-001.php?cd_dai={cd_dai}"
    )


def _fetch_m06_payload(page, *, pscube_uid: str, cd_dai: str, referer: str) -> dict:
    """v06 を開き、nc-m06-001.php の JSON をレスポンスから拾う."""
    captured: dict = {}

    def on_response(response) -> None:
        if "nc-m06-001.php" not in response.url or response.status != 200:
            return
        ctype = response.headers.get("content-type", "")
        if "json" not in ctype and "javascript" not in ctype and "text" not in ctype:
            return
        try:
            captured["payload"] = response.json()
        except Exception:
            try:
                text = response.text()
                import json as _json

                captured["payload"] = _json.loads(text)
            except Exception:
                captured["error"] = "json_parse_failed"

    page.on("response", on_response)
    view = build_v06_url(pscube_uid, cd_dai)
    page.goto(view, referer=referer, wait_until="domcontentloaded", timeout=120000)
    title = page.title() or ""
    # CDP では title が空のまま中身は取れていることがある → 空はチャレンジ扱いしない
    if title and is_challenge_title(title):
        wait_challenge(page, label=f"v06 {cd_dai}", timeout_sec=45)
    # 画面描画待ち（短め）
    try:
        page.wait_for_function(
            "() => document.querySelector('#tblDAbv2 .inner')?.innerText?.trim().length > 0",
            timeout=8000,
        )
    except Exception:
        page.wait_for_timeout(1200)
    page.wait_for_timeout(400)
    page.remove_listener("response", on_response)

    if "payload" in captured and isinstance(captured["payload"], dict):
        return captured["payload"]

    # フォールバック: fetch API
    payload = fetch_json_via_page(
        page,
        _m06_url(pscube_uid, cd_dai),
        referer=view,
    )
    if not isinstance(payload, dict):
        raise RuntimeError(f"unexpected m06 payload type {type(payload)}")
    return payload


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None or shop.ptown is None or not shop.ptown.pscube_uid:
        print("shop/pscube missing", file=sys.stderr)
        return 1
    pt = shop.ptown
    urls = build_pscube_urls(pt.pscube_uid)
    store = SqliteStore(config.storage.sqlite_path)

    tables = _table_numbers(config.storage.sqlite_path, shop.key)
    if args.dai:
        want = {str(d).zfill(4) if str(d).isdigit() and len(str(d)) <= 4 else str(d) for d in args.dai}
        # 0埋め揺れを吸収
        want |= {str(int(d)) for d in args.dai if str(d).isdigit()}
        tables = [
            d
            for d in tables
            if d in want or d.lstrip("0") in {x.lstrip("0") for x in want} or d in args.dai
        ]
        print(f"explicit dai targets={len(tables)} ({', '.join(tables)})", flush=True)
    elif args.stale_proxy:
        stale = store.load_stale_hist_proxy_dai(
            shop.key,
            max(1, args.recent_days),
            limit=args.stale_proxy_limit,
        )
        stale_set = set(stale)
        tables = [d for d in tables if d in stale_set]
        print(f"stale hist proxy targets={len(tables)}", flush=True)
    elif not args.force:
        if args.date:
            missing = set(store.load_missing_detail_dai_for_date(shop.key, args.date))
        else:
            missing = set(
                store.load_missing_detail_dai_for_recent_days(
                    shop.key, max(1, args.recent_days)
                )
            )
        tables = [d for d in tables if d in missing]
    if args.max_tables is not None:
        tables = tables[: args.max_tables]
    print(f"detail targets={len(tables)} shop={shop.key}", flush=True)
    if not tables:
        print("nothing to fetch")
        return 0

    interval_ms = int(config.scraping.request_interval_sec * 1000)
    saved_total = 0
    failed = 0

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(args.cdp, timeout=45_000)
        page = None
        for ctx in browser.contexts:
            page = pick_ready_pscube_page(ctx, pt.pscube_uid)
            if page is not None:
                break
        if page is None:
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            page.goto(pt.shop_url, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_timeout(800)
            page.goto(urls["root"], wait_until="domcontentloaded", timeout=120000)
            title = page.title() or ""
            if title and is_challenge_title(title):
                wait_challenge(page, label="pscube root", timeout_sec=120)
        else:
            print(f"reuse verified tab: {page.url}", flush=True)
        print(f"using {page.url}", flush=True)

        failed_dais: list[str] = []
        for index, cd_dai in enumerate(tables, start=1):
            try:
                payload = _fetch_m06_payload(
                    page,
                    pscube_uid=pt.pscube_uid,
                    cd_dai=cd_dai,
                    referer=pt.shop_url,
                )
                records = parse_m06_detail(
                    payload,
                    shop_key=shop.key,
                    allowed_bai=tuple(pt.allowed_bai),
                )
                # --date 指定時だけその日に絞る。通常は m06 の全日を保存（既存detailと同じ）
                if args.date:
                    records = [
                        r
                        for r in records
                        if r.business_date.isoformat() == args.date
                    ]
                n = store.save_detail_records(records)
                saved_total += n
                print(
                    f"[{index}/{len(tables)}] dai={cd_dai} rows={len(records)} saved+={n}",
                    flush=True,
                )
            except Exception as exc:
                failed += 1
                failed_dais.append(cd_dai)
                print(f"[{index}/{len(tables)}] ERROR dai={cd_dai}: {exc}", flush=True)
            page.wait_for_timeout(interval_ms)

        if failed_dais:
            print(f"requeue failed dai: {len(failed_dais)}", flush=True)
            still_failed = 0
            for index, cd_dai in enumerate(failed_dais, start=1):
                try:
                    payload = _fetch_m06_payload(
                        page,
                        pscube_uid=pt.pscube_uid,
                        cd_dai=cd_dai,
                        referer=pt.shop_url,
                    )
                    records = parse_m06_detail(
                        payload,
                        shop_key=shop.key,
                        allowed_bai=tuple(pt.allowed_bai),
                    )
                    if args.date:
                        records = [
                            r
                            for r in records
                            if r.business_date.isoformat() == args.date
                        ]
                    n = store.save_detail_records(records)
                    saved_total += n
                    failed = max(0, failed - 1)
                    print(
                        f"[retry {index}/{len(failed_dais)}] dai={cd_dai} "
                        f"rows={len(records)} saved+={n}",
                        flush=True,
                    )
                except Exception as exc:
                    still_failed += 1
                    print(
                        f"[retry {index}/{len(failed_dais)}] ERROR dai={cd_dai}: {exc}",
                        flush=True,
                    )
                page.wait_for_timeout(interval_ms)
            failed = still_failed
            if still_failed == 0:
                print("retry recovered all failed dai", flush=True)


    store.refresh_derived_fields(shop.key)
    if shop.machine_data_backend == "papimo":
        store.refresh_papimo_computed_fields(shop.key)
    store.refresh_setting_scores(shop.key)
    store.refresh_reset_judgments(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    enriched = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily_enriched.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    try:
        store.export_enriched_machine_daily_csv(shop.key, enriched)
    except Exception as exc:
        print(f"enriched export skipped: {exc}", flush=True)
    print(f"done saved_rows~{saved_total} failed={failed} csv={csv_path}", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
