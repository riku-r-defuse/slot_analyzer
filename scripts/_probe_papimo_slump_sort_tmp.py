#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

config = load_config()
client = CurlCffiClient(config.scraping)
url = "https://papimo.jp/h/00061922/hit/index_sort/226060006/1-21.73-1504624/2/0/0/1"
html = client.get(url).text
Path("_probe_detail/papimo_slump_sort.html").write_text(html, encoding="utf-8")
soup = BeautifulSoup(html, "lxml")
for row in soup.select("tr.mini_sluml")[:5]:
    dai = row.select_one("td.unit_no")
    graph = row.select_one("td.url_graph")
    print("dai", dai.get_text(strip=True) if dai else None)
    if graph:
        print(" graph text", graph.get_text(" ", strip=True))
        for img in graph.select("img"):
            print("  img", img.get("src"), img.get("title"), img.get("alt"))
