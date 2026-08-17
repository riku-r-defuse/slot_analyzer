# -*- coding: utf-8 -*-
"""P'sCUBE Cloudflare を手動突破して cookie を保存する。

自動化Chromeが「しばらくお待ちください」で止まるときは、
通常のChromeをデバッグポートで起動してからこのスクリプトを使う。

例:
  # 1) Chrome を別ターミナルで起動（プロファイルは既存のものでも可）
  & \"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe\" `
    --remote-debugging-port=9222 `
    --user-data-dir=\"$PWD\\data\\chrome_cf_profile\"

  # 2) 環境変数を付けて解除
  $env:PSCUBE_CDP_URL='http://127.0.0.1:9222'
  python scripts/unlock_pscube_cf.py --shop super_dome_shinhorikawa

  # または Playwright 有頭で長めに待つ（手動クリック用）
  python scripts/unlock_pscube_cf.py --shop super_dome_shinhorikawa --timeout 600
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.browser_profiles import playwright_profile_dir
from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient, build_pscube_urls
from slot_analyzer.pscube_warm import warm_pscube_cookies


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="P'sCUBE CF cookie unlock")
    p.add_argument("--shop", default="super_dome_shinhorikawa")
    p.add_argument("--timeout", type=int, default=600, help="challenge wait seconds")
    p.add_argument(
        "--cdp",
        default=None,
        help="Chrome DevTools URL (default: env PSCUBE_CDP_URL)",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None or shop.ptown is None or not shop.ptown.pscube_uid:
        print(f"shop/ptown/pscube_uid missing: {args.shop}", file=sys.stderr)
        return 1

    if args.cdp:
        os.environ["PSCUBE_CDP_URL"] = args.cdp

    client = CurlCffiClient(config.scraping, warmup_urls=())
    print(
        "Chrome で Cloudflare 認証を完了してください。"
        "完了すると cookie を data/pscube_cf_cookies.json に保存します。",
        flush=True,
    )
    warm_pscube_cookies(
        shop_url=shop.ptown.shop_url,
        pscube_uid=shop.ptown.pscube_uid,
        client=client,
        profile_dir=playwright_profile_dir(),
        headless=False,
        prefer_headed_on_challenge=True,
        cdp_url=args.cdp or os.environ.get("PSCUBE_CDP_URL"),
        cookie_jar=config.storage.data_dir / "pscube_cf_cookies.json",
        challenge_timeout_sec=args.timeout,
    )

    urls = build_pscube_urls(shop.ptown.pscube_uid)
    response = client.get(
        urls["machine_index"],
        headers={
            "Referer": shop.ptown.shop_url,
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    print(f"unlock ok: index HTTP {response.status_code} bytes={len(response.content)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
