#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"
OUT = PROJECT_ROOT / "_probe_detail" / "king_kawaramachi_m06_451_body.html"

UID = "c748904"
REFERER = "https://p-town.dmm.com/shops/kyoto/7049/jackpot"
PSROOT = f"https://www.pscube.jp/dedamajyoho-P-townDMMpachi/{UID}/"
CD_DAI = "0320"
URL = f"{PSROOT}cgi-bin/nc-v06-001.php?cd_dai={CD_DAI}"


def main() -> int:
    bodies: list[dict] = []
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(PROFILE),
            channel="chrome",
            headless=False,
            locale="ja-JP",
        )
        page = context.new_page()

        def on_response(response) -> None:
            if "nc-m06-001.php" not in response.url:
                return
            try:
                body = response.text()
            except Exception as exc:
                body = f"<error: {exc}>"
            bodies.append(
                {
                    "url": response.url,
                    "status": response.status,
                    "body_head": body[:2000],
                }
            )

        page.on("response", on_response)
        for target in (REFERER, PSROOT, URL):
            page.goto(target, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_timeout(3000)
        html = page.content()
        context.close()

    OUT.write_text(html[:50000], encoding="utf-8")
    meta = PROJECT_ROOT / "_probe_detail" / "king_kawaramachi_m06_451_meta.json"
    meta.write_text(json.dumps(bodies, ensure_ascii=False, indent=2), encoding="utf-8")
    print("bodies", json.dumps(bodies, ensure_ascii=False)[:500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
