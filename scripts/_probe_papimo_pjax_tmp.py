#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

config = load_config()
client = CurlCffiClient(config.scraping)

urls = [
    "https://papimo.jp/h/00061922/hit/view/1041",
    "https://papimo.jp/h/00061922/hit/index_sort/226060006/1-21.73-1504624/2/0/0/1",
    "https://papimo.jp/h/00061922/hit/index_sort/226060006/1-21.73-1504624/1/0/0/1",
]

for url in urls:
    for pjax in (False, True):
        headers = {"X-PJAX": "true", "X-PJAX-Container": "#pjax-container"} if pjax else {}
        resp = client.get(url, headers=headers)
        text = resp.text
        print("=" * 60)
        print(url, "pjax", pjax, "len", len(text))
        for pat in ["datas", "YMD_biz", "value", "outCoin", "diff", "slump", "graph_data"]:
            if pat in text:
                print("  has", pat)
        nums = re.findall(r'"value"\s*:\s*(-?\d+)', text)
        if nums:
            print("  values", nums[-5:])
