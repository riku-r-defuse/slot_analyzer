#!/usr/bin/env python3
"""Brute probe pscube uids near F-1 shop id 7055."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from curl_cffi import requests as cr
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_index

shop_url = "https://p-town.dmm.com/shops/kyoto/7055"
session = cr.Session(impersonate="chrome120")
session.get(shop_url, timeout=15)

# Generate candidate uids
candidates = []
for prefix in ["c7055", "c07055", "c70550", "c70551", "c70552", "c70553", "c70554", "c70555", "c70556"]:
    for suffix in range(0, 100):
        candidates.append(f"{prefix}{suffix:02d}" if len(prefix) < 7 else prefix)

# Also try offsets from known uids
for base in [734601, 748904]:
    for delta in range(-50, 51):
        candidates.append(f"c{base + delta:06d}")

seen = set()
hits = []
for uid in candidates:
    if uid in seen:
        continue
    seen.add(uid)
    urls = build_pscube_urls(uid)
    try:
        r = session.get(
            urls["machine_index"],
            headers={"Referer": shop_url, "X-Requested-With": "XMLHttpRequest"},
            timeout=8,
        )
        if r.status_code != 200:
            continue
        data = r.json()
        if not data or "Ki" not in str(data):
            continue
        models = parse_machine_index(data)
        if not models:
            continue
        bais = sorted({m.bai for m in models})
        if 21.73 in bais or 21.7 in bais:
            hits.append((uid, len(models), bais))
            print(f"HIT {uid}: models={len(models)} bais={bais}")
    except Exception:
        pass

print(f"\nTotal hits with 21.7x bai: {len(hits)}")
