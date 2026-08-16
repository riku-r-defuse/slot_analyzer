#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

config = load_config()
client = CurlCffiClient(config.scraping)
base = "https://papimo.jp"

candidates = [
    "/h/slp/00061922/1041/226060006/20260713/43/0/18/rateX=1&rateY=0.5/.png",
    "/h/slp/00061922/1041/226060006/20260713/43/0/18/rateX=1&rateY=0.5/",
    "/h/slp/00061922/1041/226060006/20260713/43/0/18/",
    "/h/slp/00061922/1041/226060006/20260713/",
    "/h/00061922/hit/slp/1041/20260713",
    "/h/00061922/hit/graph_data/1041/20260713",
]

for path in candidates:
    url = base + path
    try:
        resp = client.get(url)
        ct = resp.headers.get("content-type", "")
        body = resp.content[:500]
        print(path)
        print("  status", resp.status_code, "ct", ct, "len", len(resp.content))
        if "json" in ct or "text" in ct:
            print("  body", body[:300])
    except Exception as exc:
        print(path, "ERR", exc)
