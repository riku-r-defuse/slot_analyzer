# -*- coding: utf-8 -*-
"""Use already-open CDP pscube tab to fetch listing (browser fetch, not curl)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from playwright.sync_api import sync_playwright

from slot_analyzer.config import load_config
from slot_analyzer.parsers.ptown_parser import parse_machine_daily, parse_machine_index
from slot_analyzer.pscube_client import build_machine_page_urls, build_pscube_urls
from slot_analyzer.pscube_warm import (
    cookie_jar_path,
    fetch_json_via_page,
    is_challenge_title,
    pick_ready_pscube_page,
    save_cookie_jar,
    wait_challenge,
)
from slot_analyzer.storage.sqlite_store import SqliteStore


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser()
    p.add_argument("--shop", default="super_dome_shinhorikawa")
    p.add_argument("--cdp", default="http://127.0.0.1:9222")
    p.add_argument("--days", type=int, default=1)
    p.add_argument("--max-machines", type=int, default=None)
    p.add_argument("--no-save", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None or shop.ptown is None or not shop.ptown.pscube_uid:
        print("shop missing", file=sys.stderr)
        return 1
    pt = shop.ptown
    urls = build_pscube_urls(pt.pscube_uid)
    day_offsets = tuple(range(max(1, min(args.days, 8))))

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(args.cdp)
        page = None
        for ctx in browser.contexts:
            page = pick_ready_pscube_page(ctx, pt.pscube_uid)
            if page is not None:
                break
        if page is None:
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(urls["root"], wait_until="domcontentloaded", timeout=120000)
            wait_challenge(page, label="pscube root", timeout_sec=180)

        print(f"using {page.url} title={(page.title() or '')[:40]!r}")
        if not (page.title() or "").strip() or is_challenge_title(page.title() or ""):
            wait_challenge(page, label="pscube root", timeout_sec=120)

        save_cookie_jar(cookie_jar_path(config.storage.data_dir), page.context.cookies())
        models_raw = fetch_json_via_page(page, urls["machine_index"], referer=pt.shop_url)
        models = parse_machine_index(models_raw)
        models = [m for m in models if m.bai in set(pt.allowed_bai)]
        if args.max_machines is not None:
            models = models[: args.max_machines]
        print(f"models={len(models)} days={day_offsets}")

        records = []
        for index, model in enumerate(models, start=1):
            view_url, data_url = build_machine_page_urls(
                pt.pscube_uid,
                machine_name=model.machine_name,
                bai=model.bai,
            )
            page.goto(view_url, wait_until="domcontentloaded", timeout=120000)
            if is_challenge_title(page.title() or ""):
                wait_challenge(page, label=f"view {model.machine_name}", timeout_sec=90)
            payload = fetch_json_via_page(page, data_url, referer=view_url)
            batch = parse_machine_daily(
                payload,
                shop_key=shop.key,
                machine_name=model.machine_name,
                bai=model.bai,
                cd_kisyu=model.cd_kisyu,
                day_offsets=day_offsets,
            )
            records.extend(batch)
            if index % 5 == 0 or index == len(models):
                print(f"[{index}/{len(models)}] {model.machine_name} +{len(batch)}", flush=True)
            page.wait_for_timeout(int(config.scraping.request_interval_sec * 1000))

    print(f"Fetched {len(records)} records")
    if args.no_save:
        return 0
    store = SqliteStore(config.storage.sqlite_path)
    islands = store.sync_islands_from_machine_models(shop.key, models)
    saved = store.save_machine_daily_records(records)
    store.refresh_derived_fields(shop.key)
    csv_path = config.storage.csv_dir / f"{shop.key}_ptown_machine_daily.csv"
    store.export_machine_daily_csv(shop.key, csv_path)
    print(f"saved={saved} islands={islands} csv={csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
