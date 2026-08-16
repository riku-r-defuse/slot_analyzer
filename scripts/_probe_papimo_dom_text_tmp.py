#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"


def main() -> int:
    url = "https://papimo.jp/h/00061922/hit/view/1041"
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
        page.goto(url, wait_until="networkidle", timeout=120000)
        texts: list[str] = []
        for selector in [
            "#tab-graph-today",
            ".panel-graph-today",
            "#pjax-container",
            "svg text",
            ".highcharts-data-label",
            ".graph-label",
        ]:
            for node in page.query_selector_all(selector):
                text = (node.inner_text() or "").strip()
                if text:
                    texts.append(f"{selector}: {text[:200]}")
        # click スランプ tab if exists
        for selector in ["#tabSlump", "label[for='tabSlump']"]:
            try:
                page.click(selector, timeout=2000)
                page.wait_for_timeout(2000)
                break
            except Exception:
                continue
        slump_text = (page.inner_text("#pjax-slump-container") or "").strip()
        context.close()

    out = {"texts": texts, "slump": slump_text[:1000]}
    Path("_probe_detail/papimo_playwright_texts.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
