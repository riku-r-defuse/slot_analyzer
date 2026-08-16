#!/usr/bin/env python3
"""Automated F-1 pscube_uid discovery - search by 21.73bai + ~30 models."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from curl_cffi import requests as cr
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_index

SHOP_URL = "https://p-town.dmm.com/shops/kyoto/7055"
SESSION = cr.Session(impersonate="chrome120")
SESSION.get(SHOP_URL, timeout=20)

# Known Kyoto shops for reference
KNOWN = {
    "c734601": "super_dome_shinhorikawa",
    "c748904": "king_kawaramachi",
}

def check_uid(uid: str) -> dict | None:
    try:
        r = SESSION.get(
            build_pscube_urls(uid)["machine_index"],
            headers={"Referer": SHOP_URL, "X-Requested-With": "XMLHttpRequest"},
            timeout=6,
        )
        if r.status_code != 200:
            return None
        models = parse_machine_index(r.json())
        if not models:
            return None
        bais = sorted({round(m.bai, 2) for m in models})
        slot = [m for m in models if abs(m.bai - 21.73) < 0.15 or abs(m.bai - 21.7) < 0.15]
        return {
            "uid": uid,
            "total": len(models),
            "slot_count": len(slot),
            "bais": bais,
            "names": [m.machine_name for m in slot[:5]],
        }
    except Exception:
        return None

# Phase 1: shop-id derived patterns
candidates: list[str] = []
for fmt in ["c{:07d}", "c{:06d}", "c7055{:02d}", "c07055{:01d}"]:
    for n in range(0, 1000):
        candidates.append(fmt.format(n))

# Phase 2: scan c7xxxxx range (Kyoto-ish cluster around known uids)
for n in range(700000, 760000):
    candidates.append(f"c{n:06d}")

seen: set[str] = set()
hits: list[dict] = []
for i, uid in enumerate(candidates):
    if uid in seen or uid in KNOWN:
        continue
    seen.add(uid)
    info = check_uid(uid)
    if info is None:
        continue
    # F-1: 158台, 46枚=21.73, expect ~25-40 slot machine types
    if info["slot_count"] >= 20 and (
        any(abs(b - 21.73) < 0.15 for b in info["bais"])
        or any(abs(b - 21.7) < 0.15 for b in info["bais"])
    ):
        hits.append(info)
        print(f"CANDIDATE {info['uid']}: slot_models={info['slot_count']} total={info['total']} bais={info['bais']}")
        print(f"  names: {info['names']}")
    if i % 5000 == 0 and i > 0:
        print(f"... scanned {i}, hits={len(hits)}", flush=True)

print(f"\nDone. candidates with 21.7x and 20+ models: {len(hits)}")
for h in hits:
    print(h)
