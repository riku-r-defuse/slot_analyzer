#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"
OUT = PROJECT_ROOT / "_probe_detail" / "papimo_network_hits.json"


def main() -> int:
    url = "https://papimo.jp/h/00061922/hit/view/1041"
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
            url_text = response.url
            if not any(
                key in url_text
                for key in ("slp", "graph", "slump", "hit_graph", "json", "data")
            ):
                return
            entry = {"url": url_text, "type": response.headers.get("content-type", "")}
            try:
                if "json" in entry["type"] or "text" in entry["type"]:
                    entry["body"] = response.text()[:2000]
            except Exception:
                pass
            hits.append(entry)

        page.on("response", on_response)
        page.goto(url, wait_until="networkidle", timeout=120000)
        for selector in ["#tabSlump", "label[for='tabSlump']", "text=スランプ"]:
            try:
                page.click(selector, timeout=3000)
                page.wait_for_timeout(2000)
                break
            except Exception:
                continue
        page.wait_for_timeout(3000)
        context.close()

    OUT.write_text(json.dumps(hits, ensure_ascii=False, indent=2), encoding="utf-8")
    print("hits", len(hits))
    for hit in hits[:20]:
        print(hit.get("url", "")[:150])
        if "body" in hit:
            print(" ", hit["body"][:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
