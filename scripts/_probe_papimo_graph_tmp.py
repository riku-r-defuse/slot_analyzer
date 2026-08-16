#!/usr/bin/env python3
from __future__ import annotations

import re
from pathlib import Path

html = Path("_probe_detail/papimo_playwright_page.html").read_text(encoding="utf-8")
for pat in [
    "graphDatas",
    "slumpDatas",
    "historyDatas",
    "outDatas",
    "medalDatas",
    "diffDatas",
    "dataGraph",
    "graph_data",
    '"datas"',
    '"src"',
]:
    if pat in html:
        index = html.index(pat)
        print(pat, html[index : index + 400].replace("\n", " ")[:400])

nums = re.findall(r'"y"\s*:\s*(-?\d+)', html)
print("y count", len(nums), "tail", nums[-15:] if nums else [])

values = re.findall(r'"value"\s*:\s*(-?\d+)', html)
print("value count", len(values), "tail", values[-15:] if values else [])
