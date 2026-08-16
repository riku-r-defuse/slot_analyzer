#!/usr/bin/env python3
import re
import requests

# Search minpachi for F-1
urls = [
    "https://minpachi.com/?s=F-1",
    "https://minpachi.com/f-1/",
    "https://minpachi.com/f1/",
]
for url in urls:
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True)
        print(f"\n{url} -> {r.url} status={r.status_code}")
        papimo = re.findall(r"papimo\.jp/h/(\d{8})", r.text)
        print(f"  papimo codes: {sorted(set(papimo))}")
        ptown = re.findall(r"p-town\.dmm\.com/shops/kyoto/(\d+)", r.text)
        print(f"  ptown ids: {sorted(set(ptown))}")
        if "F-1" in r.text or "F－1" in r.text:
            print("  Has F-1 mention")
    except Exception as e:
        print(f"{url}: {e}")

# Try papimo store list for Kyoto
r = requests.get("https://papimo.jp/h/", timeout=20, headers={"User-Agent": "Mozilla/5.0"})
codes = re.findall(r"/h/(\d{8})/", r.text)
print(f"\npapimo /h/ codes count: {len(set(codes))}")
