#!/usr/bin/env python3
from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup

html = Path("_probe_detail/papimo_view_1041_fresh.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "lxml")

for sel in [
    ".panel-graph-today",
    "#tab-graph-today",
    "#history-graph-data",
    ".graph-caption",
    ".out-coin",
    ".diff",
    "table.data",
    ".data-caption",
]:
    nodes = soup.select(sel)
    print(sel, len(nodes))
    for node in nodes[:2]:
        print(" ", node.get_text(" | ", strip=True)[:300])

for img in soup.select("img[src*='hit_graph'], img[src*='slp']"):
    print("IMG", img.get("src"))

scripts = "\n".join(s.string or "" for s in soup.find_all("script"))
for pat in [r"var\s+\w+\s*=\s*\[[^\]]{10,500}\]", r"graphDatas?\s*=\s*[^;]+", r"outCoin[^;]+"]:
    for m in re.finditer(pat, scripts):
        print("SCRIPT MATCH", m.group(0)[:250])
