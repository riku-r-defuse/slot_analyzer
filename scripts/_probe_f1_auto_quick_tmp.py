#!/usr/bin/env python3
"""Quick automated probes for F-1 pscube_uid without phone."""
import json
import re
import sys
from pathlib import Path

import requests
from curl_cffi import requests as cr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_index

SHOP_ID = 7055
SHOP_URL = f"https://p-town.dmm.com/shops/kyoto/{SHOP_ID}"

# 1) P-town ajax/api patterns
print("=== P-town API probe ===")
endpoints = [
    f"https://p-town.dmm.com/ajax/shops/jackpot/{SHOP_ID}",
    f"https://p-town.dmm.com/ajax/shops/slot_jackpot/{SHOP_ID}",
    f"https://p-town.dmm.com/ajax/shops/machine_data/{SHOP_ID}",
    f"https://p-town.dmm.com/api/shops/{SHOP_ID}",
    f"https://p-town.dmm.com/shops/kyoto/{SHOP_ID}/jackpot",
]
for url in endpoints:
    for label, client in [("curl", lambda u: cr.get(u, impersonate="chrome120", timeout=15))]:
        try:
            r = client(url)
            uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)
            if uids or (r.status_code == 200 and "json" in r.headers.get("content-type", "")):
                print(f"  {url}: status={r.status_code} uids={uids}")
                if r.text[:500]:
                    print(f"    preview: {r.text[:300]}")
        except Exception as e:
            print(f"  {url}: {e}")

# 2) App-like User-Agent on jackpot
print("\n=== App UA probe ===")
ua = "DMMpachiTown/5.0.0 (Android 14; Mobile)"
r = cr.get(f"{SHOP_URL}/jackpot", impersonate="chrome120", headers={"User-Agent": ua}, timeout=20)
uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)
print(f"  jackpot+appUA: status={r.status_code} len={len(r.text)} uids={uids} app_msg={'アプリ' in r.text}")

# 3) Targeted uid patterns from shop_id
print("\n=== Targeted pscube scan ===")
session = cr.Session(impersonate="chrome120")
session.get(SHOP_URL, timeout=15)

patterns = []
for base in [7055, 70550, 70555, 705500, 705501, 705502, 705503, 705504, 705505,
             705506, 705507, 705508, 705509, 705510, 705520, 705530, 705540, 705550,
             705560, 705570, 705580, 705590, 705600, 705601, 705602, 705603]:
    patterns.append(f"c{base:06d}")
for suffix in range(0, 200):
    patterns.append(f"c7055{suffix:02d}")
    patterns.append(f"c07055{suffix:02d}")

hits = []
for uid in patterns:
    try:
        r = session.get(
            build_pscube_urls(uid)["machine_index"],
            headers={"Referer": SHOP_URL, "X-Requested-With": "XMLHttpRequest"},
            timeout=5,
        )
        if r.status_code != 200:
            continue
        models = parse_machine_index(r.json())
        if not models:
            continue
        bais = sorted({round(m.bai, 2) for m in models})
        slot = [m for m in models if abs(m.bai - 21.73) < 0.2]
        if len(slot) >= 15:
            hits.append((uid, len(models), len(slot), bais))
            print(f"  HIT {uid}: total={len(models)} slot21.73={len(slot)} bais={bais}")
    except Exception:
        pass

print(f"\nTargeted hits: {len(hits)}")
