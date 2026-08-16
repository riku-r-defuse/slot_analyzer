#!/usr/bin/env python3
from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup

html = Path("_probe_detail/papimo_dai_1041.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "lxml")

for node in soup.select(
    "#tab-graph-today, #history-graph-data, .panel-graph-today, .panel-graph-some, svg, .graph"
):
    text = node.get_text(" ", strip=True)
    if text:
        print("NODE", node.name, node.get("id"), text[:200])

for script in soup.find_all("script"):
    body = script.string or ""
    if not body:
        continue
    for keyword in ("datas", "graph", "slump", "coin", "medal", "out", "diff", "value"):
        if keyword in body.lower():
            lines = [line.strip() for line in body.splitlines() if keyword in line.lower()]
            if lines:
                print("SCRIPT", keyword)
                for line in lines[:5]:
                    print(" ", line[:250])

# inline attributes
for m in re.finditer(r"data-[a-z-]+=\"[^\"]+\"", html):
    s = m.group(0)
    if any(k in s for k in ("graph", "coin", "diff", "slump")):
        print("ATTR", s[:200])
