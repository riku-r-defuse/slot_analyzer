#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"


def probe(url: str) -> None:
    hits: list[dict] = []
    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                str(PROFILE),
                channel="chrome",
                headless=True,
                locale="ja-JP",
            )
        except Exception:
            context = p.chromium.launch_persistent_context(str(PROFILE), headless=True)
        page = context.new_page()

        def on_response(response) -> None:
            if response.status != 200:
                return
            if "pscube" in response.url or "nc-m0" in response.url or "dedamajyoho" in response.url:
                hits.append({"url": response.url, "type": response.headers.get("content-type", "")})

        page.on("response", on_response)
        page.goto(url, wait_until="networkidle", timeout=120000)
        html = page.content()
        context.close()

    uids = sorted(set(re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", html)))
    print(f"URL: {url}")
    print(f"uids: {uids}")
    print(f"hits: {len(hits)}")
    for h in hits[:8]:
        print(f"  {h['url'][:150]}")
    print()


def main() -> int:
    for url in [
        "https://p-town.dmm.com/shops/kyoto/7055/jackpot",
        "https://p-town.dmm.com/shops/kyoto/7055",
    ]:
        probe(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
