#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

COOKIE_RE = re.compile(r"\$\.cookie\('_d2', '([^']+)'")


def fetch_html(client: CurlCffiClient, url: str) -> str:
    first = client.get(url)
    match = COOKIE_RE.search(first.text)
    if match:
        client._session.cookies.set("_d2", match.group(1), domain=".min-repo.com", path="/")  # noqa: SLF001
        return client.get(url).text
    return first.text


def count_rows(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    count = 0
    for table in soup.select("table.kishu"):
        for row in table.find_all("tr"):
            cells = [td.get_text(strip=True) for td in row.find_all("td")]
            if len(cells) >= 3 and cells[1].isdigit():
                count += 1
    return count


def main() -> int:
    config = load_config()
    client = CurlCffiClient(config.scraping)
    base = "https://min-repo.com/3221907/"
    fetch_html(client, base)
    machines = [
        "L+ULTRAMAN+%E6%9C%80%E7%B5%82%E6%B1%BA%E6%88%A6",
        "L%E6%9D%B1%E4%BA%AC%E5%96%B0%E7%A8%AE",
        "%E3%82%B8%E3%83%A3%E3%82%B0%E3%83%A9%E3%83%BC%E3%82%AC%E3%83%BC%E3%83%AB%E3%82%BASS",
        "7",
        "8",
    ]
    for machine in machines:
        url = f"{base}?kishu={machine}"
        html = fetch_html(client, url)
        print(machine, "len", len(html), "rows", count_rows(html))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
