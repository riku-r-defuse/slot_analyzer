#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.parsers.minrepo_parser import parse_int_value

COOKIE_RE = re.compile(r"\$\.cookie\('_d2', '([^']+)'")


def fetch(session: requests.Session, url: str) -> str:
    first = session.get(url, timeout=30)
    first.raise_for_status()
    match = COOKIE_RE.search(first.text)
    if match:
        session.cookies.set("_d2", match.group(1), domain=".min-repo.com", path="/")
        second = session.get(url, timeout=30)
        second.raise_for_status()
        return second.text
    return first.text


def main() -> int:
    config = load_config()
    session = requests.Session()
    session.headers["User-Agent"] = config.scraping.user_agent
    base = "https://min-repo.com/3221907/"
    fetch(session, base)
    for dai in ["1041", "1091", "1001"]:
        url = f"{base}?num={dai}"
        html = session.get(url, timeout=30).text
        soup = BeautifulSoup(html, "lxml")
        print(url, "len", len(html))
        for table in soup.select("table.kishu"):
            headers = [th.get_text(strip=True) for th in table.find_all("th")]
            for row in table.find_all("tr"):
                cells = [td.get_text(strip=True) for td in row.find_all("td")]
                if cells:
                    print(" ", headers, cells)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
