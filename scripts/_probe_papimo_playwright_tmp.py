#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    url = "https://papimo.jp/h/00061922/hit/view/1041"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, wait_until="networkidle", timeout=120000)
        page.wait_for_timeout(2000)
        html = page.content()
        text = page.inner_text("body")
        browser.close()

    out = PROJECT_ROOT / "_probe_detail" / "papimo_playwright_page.html"
    out.write_text(html, encoding="utf-8")
    print("html_len", len(html))
    for line in text.splitlines():
        if "枚" in line or "差" in line or "出玉" in line:
            print("TEXT", line.strip()[:120])
    soup = BeautifulSoup(html, "lxml")
    for node in soup.select("svg text, .panel-graph-today text, .panel-graph-some text"):
        t = node.get_text(strip=True)
        if t:
            print("SVG", t)
    for m in re.finditer(r"[-+]?[\d,]+枚", html):
        print("HTML", m.group(0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
