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


def count_dai_rows(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    count = 0
    for table in soup.select("table.kishu"):
        headers = [th.get_text(strip=True) for th in table.find_all("th")]
        if "台番" in headers and "差枚" in headers:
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
    for suffix in ["?kishu=all", "?kishu=all&sort=num", "?kishu=all&sort=game"]:
        url = base + suffix.split("?", 1)[1]
        if "?" in suffix:
            url = base.rstrip("/") + "/" + suffix
        html = fetch_html(client, url)
        print(suffix, "len", len(html), "rows", count_dai_rows(html))
        if count_dai_rows(html) > 0:
            Path("_probe_detail/minrepo_kishu_all.html").write_text(html, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
