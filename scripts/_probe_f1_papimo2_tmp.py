#!/usr/bin/env python3
"""Search PAPIMO for F-1 store code."""
import re
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0"}

# Try papimo search endpoints
searches = [
    "https://papimo.jp/search/?q=F-1",
    "https://papimo.jp/search/?q=F%E3%83%BC1",
    "https://papimo.jp/search/?q=%EF%BC%A6%EF%BC%8D%EF%BC%91",
    "https://papimo.jp/?s=F-1",
]

for url in searches:
    try:
        r = requests.get(url, timeout=20, headers=HEADERS)
        codes = re.findall(r"/h/(\d{8})/", r.text)
        names = re.findall(r"title=\"([^\"]+)\"", r.text)
        print(f"\n{url}")
        print(f"  status={r.status_code} codes={sorted(set(codes))}")
        for n in names:
            if "F" in n or "f" in n.lower():
                print(f"  name: {n}")
    except Exception as e:
        print(f"{url}: {e}")

# Try minpachi page for data links
r = requests.get("https://minpachi.com/f-1/", timeout=20, headers=HEADERS)
# Look for 台データ links
for pat in [
    r"https?://[^\s\"']+",
]:
    links = re.findall(pat, r.text)
    interesting = [l for l in links if any(x in l for x in ["papimo", "pscube", "dmm", "data"])]
    print(f"\nminpachi interesting links ({len(interesting)}):")
    for l in sorted(set(interesting))[:20]:
        print(f"  {l}")

# Try p-town API or JSON endpoints
api_urls = [
    "https://p-town.dmm.com/api/shops/7055",
    "https://p-town.dmm.com/shops/kyoto/7055.json",
]
for url in api_urls:
    try:
        r = requests.get(url, timeout=15, headers=HEADERS)
        print(f"\n{url}: status={r.status_code} type={r.headers.get('content-type')}")
        if r.status_code == 200:
            text = r.text[:500]
            print(f"  preview: {text}")
            uids = re.findall(r"c\d{6}", r.text)
            if uids:
                print(f"  uids: {sorted(set(uids))}")
    except Exception as e:
        print(f"{url}: {e}")

# Check if F-1 uses same pscube as another store - search pscube directory
# Try common pattern: search ptown page source for embedded JSON
r = requests.get("https://p-town.dmm.com/shops/kyoto/7055", timeout=20, headers=HEADERS)
json_blocks = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', r.text, re.DOTALL)
print(f"\nJSON-LD blocks on 7055: {len(json_blocks)}")
for block in json_blocks[:2]:
    if "F" in block or "7055" in block:
        print(block[:300])

# Search for store in papimo via area
r = requests.get("https://papimo.jp/h/26/", timeout=20, headers=HEADERS)  # Kyoto?
print(f"\npapimo area page: status={r.status_code} len={len(r.text)}")
if "F" in r.text:
    for m in re.finditer(r"F.?1", r.text):
        start = max(0, m.start()-50)
        print(f"  context: {r.text[start:m.start()+50]}")
