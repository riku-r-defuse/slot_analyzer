#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"
OUT = PROJECT_ROOT / "_probe_detail" / "king_kawaramachi_m06_probe.json"

UID = "c748904"
REFERER = "https://p-town.dmm.com/shops/kyoto/7049/jackpot"
CD_DAI = "0320"
URL = f"https://www.pscube.jp/dedamajyoho-P-townDMMpachi/{UID}/cgi-bin/nc-v06-001.php?cd_dai={CD_DAI}"


def main() -> int:
    hits: list[dict] = []
    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                str(PROFILE),
                channel="chrome",
                headless=False,
                locale="ja-JP",
            )
        except Exception:
            context = p.chromium.launch_persistent_context(str(PROFILE), headless=False)
        page = context.new_page()

        def on_response(response) -> None:
            hits.append(
                {
                    "url": response.url,
                    "status": response.status,
                    "type": response.headers.get("content-type", ""),
                }
            )

        page.on("response", on_response)
        page.goto(REFERER, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(2000)
        page.goto(URL, referer=REFERER, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(8000)
        html = page.content()
        context.close()

    payload_urls = [h for h in hits if "nc-m06-001.php" in h["url"]]
    inner_text = re.search(r'id="tblDAbv2"[^>]*>.*?class="inner"[^>]*>(.*?)</div>', html, re.S)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "url": URL,
                "m06_responses": payload_urls,
                "response_count": len(hits),
                "responses": hits[:30],
                "has_tblDAbv2": "tblDAbv2" in html,
                "title": re.search(r"<title>(.*?)</title>", html, re.S).group(1) if re.search(r"<title>(.*?)</title>", html, re.S) else None,
                "inner_snippet": (inner_text.group(1)[:200] if inner_text else None),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("wrote", OUT)
    print("m06 responses", payload_urls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
