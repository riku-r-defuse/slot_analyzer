#!/usr/bin/env python3
import json
import re
import sys
from pathlib import Path

import requests

urls = [
    "https://p-town.dmm.com/shops/kyoto/7055",
    "https://p-town.dmm.com/shops/kyoto/7055/jackpot",
    "https://p-town.dmm.com/shops/kyoto/7055/informations",
    "https://p-town.dmm.com/shops/kyoto/7055/schedule",
]
for url in urls:
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    uids = sorted(set(re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)))
    cids = sorted(set(re.findall(r"\bc\d{6}\b", r.text)))
    app = "アプリ" in r.text
    print(f"\n{url}")
    print(f"  status={r.status_code} len={len(r.text)} app_only={app}")
    print(f"  pscube_uids={uids}")
    print(f"  c_ids={cids}")

# Try pscube API discovery via shop list
r = requests.get("https://p-town.dmm.com/shops/kyoto", timeout=20, headers={"User-Agent": "Mozilla/5.0"})
if "7055" in r.text:
    idx = r.text.find("7055")
    print("\n7055 context:", r.text[max(0,idx-200):idx+200])
