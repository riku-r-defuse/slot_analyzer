#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

config = load_config()
client = CurlCffiClient(config.scraping)
html = client.get("https://papimo.jp/h/00061922/hit/view/1041").text
Path("_probe_detail/papimo_view_1041_fresh.html").write_text(html, encoding="utf-8")

for m in re.finditer(r'"value"\s*:\s*(-?\d+)', html):
    start = max(0, m.start() - 120)
    print(html[start : m.end() + 40].replace("\n", " ")[:200])

# try JSON blobs
for m in re.finditer(r"\{[^{}]{0,2000}\"datas\"[^{}]{0,2000}\}", html):
    blob = m.group(0)
    print("BLOB", blob[:300])

# hidden inputs
from bs4 import BeautifulSoup

soup = BeautifulSoup(html, "lxml")
for inp in soup.select("input[type=hidden]"):
    val = inp.get("value", "")
    if val and len(val) > 20:
        print("hidden", inp.get("id"), val[:200])
