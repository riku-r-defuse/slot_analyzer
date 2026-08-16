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
        second = client.get(url)
        return second.text
    return first.text


def main() -> int:
    config = load_config()
    client = CurlCffiClient(config.scraping)
    url = "https://min-repo.com/3221907/"
    html = fetch_html(client, url)
    print("len", len(html))
    Path("_probe_detail/minrepo_3221907.html").write_text(html, encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")
    for table in soup.select("table"):
        headers = [th.get_text(strip=True) for th in table.find_all("th")]
        if not headers:
            continue
        if any(k in "".join(headers) for k in ("差枚", "G数", "台番", "台")):
            print("TABLE", headers)
            for row in table.find_all("tr")[:8]:
                cells = [td.get_text(strip=True) for td in row.find_all(["th", "td"])]
                if cells:
                    print(" ", cells)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
