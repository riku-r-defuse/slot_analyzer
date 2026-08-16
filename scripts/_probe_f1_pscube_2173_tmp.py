#!/usr/bin/env python3
"""Search pscube uids with 21.73 bai (~46枚) matching F-1 slot count."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from curl_cffi import requests as cr
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_index

shop_url = "https://p-town.dmm.com/shops/kyoto/7055"
session = cr.Session(impersonate="chrome120")
session.get(shop_url, timeout=15)

hits = []
for num in range(700000, 760000):
    uid = f"c{num:06d}"
    urls = build_pscube_urls(uid)
    try:
        r = session.get(
            urls["machine_index"],
            headers={"Referer": shop_url, "X-Requested-With": "XMLHttpRequest"},
            timeout=5,
        )
        if r.status_code != 200:
            continue
        models = parse_machine_index(r.json())
        if not models:
            continue
        bais = {round(m.bai, 2) for m in models}
        if 21.73 in bais or any(abs(b - 21.73) < 0.05 for b in bais):
            slot21 = [m for m in models if abs(m.bai - 21.73) < 0.1]
            hits.append((uid, len(models), len(slot21), sorted(bais)))
            print(f"HIT {uid}: total={len(models)} slot21.73={len(slot21)} bais={sorted(bais)}")
    except Exception:
        pass

print(f"hits: {len(hits)}")
