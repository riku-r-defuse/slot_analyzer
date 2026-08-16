#!/usr/bin/env python3
import re
import requests
from curl_cffi import requests as cr

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "*/*"}

endpoints = [
    "https://p-town.dmm.com/ajax/shops/jackpot/7055",
    "https://p-town.dmm.com/ajax/shops/dedama/7055",
    "https://p-town.dmm.com/ajax/shops/machine/7055",
    "https://p-town.dmm.com/shops/kyoto/7055/dedama",
    "https://p-town.dmm.com/shops/kyoto/7055/machines",
    "https://p-town.dmm.com/shops/kyoto/7055/slot",
    "https://p-town.dmm.com/shops/kyoto/7055/informations",
]

for url in endpoints:
    for client_name, get in [("requests", requests.get), ("curl_cffi", lambda u: cr.get(u, impersonate="chrome120", timeout=20))]:
        try:
            r = get(url, headers=HEADERS, timeout=15) if client_name == "requests" else get(url)
            text = r.text
            uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", text)
            cids = re.findall(r"\bc\d{6}\b", text)
            if r.status_code != 404 or uids or cids:
                print(f"{client_name} {url}: status={r.status_code} len={len(text)} uids={uids} cids={sorted(set(cids))[:5]}")
                if uids:
                    print(f"  FOUND: {uids}")
        except Exception as e:
            print(f"{client_name} {url}: {e}")

# Compare with king 7049 jackpot for reference
r = cr.get("https://p-town.dmm.com/shops/kyoto/7049/jackpot", impersonate="chrome120", timeout=20)
uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)
print(f"\nReference king 7049 uids: {uids}")
