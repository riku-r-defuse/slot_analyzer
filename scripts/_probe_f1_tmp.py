#!/usr/bin/env python3
"""Probe F-1 (京都河原町) data sources."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"


def probe_minrepo() -> None:
    print("=== Minrepo tags ===")
    tags = ["F－1", "F-1", "Ｆ－１", "F１", "F1", "F－1京都河原町", "F-1京都河原町"]
    for tag in tags:
        url = f"https://min-repo.com/tag/{tag}/"
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200 and "記事がありません" not in r.text:
                soup = BeautifulSoup(r.text, "html.parser")
                articles = soup.select("article.post")
                print(f"  Tag: {tag!r} -> articles={len(articles)}")
                if articles:
                    title = articles[0].select_one("h2, h3, .entry-title")
                    print(f"    First: {title.get_text(strip=True) if title else '?'}")
            else:
                print(f"  Tag: {tag!r} -> status={r.status_code}, no articles")
        except Exception as e:
            print(f"  Tag: {tag!r} -> error: {e}")


def probe_ptown_requests() -> None:
    print("\n=== P-town 7055 (requests) ===")
    url = "https://p-town.dmm.com/shops/kyoto/7055/jackpot"
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    print(f"  Status: {r.status_code}, Length: {len(r.text)}")
    uids = sorted(set(re.findall(r"c\d{6}", r.text)))
    print(f"  c-ids: {uids}")
    if "アプリ" in r.text:
        print("  Has app-only message")
    m = re.search(r"shop-name[^>]*>([^<]+)", r.text)
    if m:
        print(f"  Shop name: {m.group(1).strip()}")


def probe_ptown_playwright() -> None:
    print("\n=== P-town 7055 (playwright) ===")
    from playwright.sync_api import sync_playwright

    url = "https://p-town.dmm.com/shops/kyoto/7055/jackpot"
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
                hits.append(
                    {
                        "url": response.url,
                        "type": response.headers.get("content-type", ""),
                    }
                )

        page.on("response", on_response)
        page.goto(url, wait_until="networkidle", timeout=120000)
        html = page.content()
        context.close()

    uids = sorted(set(re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", html)))
    print(f"  pscube_uids: {uids}")
    print(f"  network hits: {len(hits)}")
    for h in hits[:5]:
        print(f"    {h['url'][:120]}")


def probe_papimo() -> None:
    print("\n=== PAPIMO search ===")
    # Search papimo for F-1
    search_url = "https://papimo.jp/"
    r = requests.get(search_url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
    # Try direct store search
    for q in ["F-1", "F－1", "F1", "7055"]:
        url = f"https://papimo.jp/search/?q={q}"
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if "F" in r.text or "f1" in r.text.lower():
                codes = re.findall(r"/h/(\d{8})/", r.text)
                print(f"  Search {q!r}: codes={sorted(set(codes))[:5]}")
        except Exception as e:
            print(f"  Search {q!r}: error {e}")

    # Try minpachi for papimo link
    url = "https://minpachi.com/?s=F-1"
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        papimo_links = re.findall(r"https://papimo\.jp/h/(\d{8})/", r.text)
        print(f"  minpachi papimo codes: {sorted(set(papimo_links))}")
    except Exception as e:
        print(f"  minpachi error: {e}")


def main() -> int:
    probe_minrepo()
    probe_ptown_requests()
    try:
        probe_ptown_playwright()
    except Exception as e:
        print(f"  Playwright error: {e}")
    probe_papimo()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
