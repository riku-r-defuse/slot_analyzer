#!/usr/bin/env python3
"""Try to discover F-1 pscube_uid via various endpoints."""
import re
import requests
from curl_cffi import requests as cr

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "*/*"}

# Try pscube shop list / search patterns
candidates = [
    "https://www.pscube.jp/",
    "https://www.pscube.jp/dedamajyoho-P-townDMMpachi/",
    "https://p-town.dmm.com/ajax/shops/7055/jackpot",
    "https://p-town.dmm.com/ajax/shops/7055/slot",
    "https://p-town.dmm.com/shops/kyoto/7055/slot",
    "https://p-town.dmm.com/shops/kyoto/7055/pachislot",
    "https://p-town.dmm.com/shops/kyoto/7055/pachinko",
]

for url in candidates:
    for name, get in [("curl", lambda u: cr.get(u, impersonate="chrome120", timeout=20))]:
        try:
            r = get(url)
            uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)
            if r.status_code != 404 or uids:
                print(f"{url}: status={r.status_code} len={len(r.text)} uids={uids}")
                if "F" in r.text and "7055" in r.text:
                    idx = r.text.find("7055")
                    print("  context:", r.text[max(0,idx-100):idx+200][:300])
        except Exception as e:
            print(f"{url}: {e}")

# Brute nearby uids from king c748904 and shinhorikawa c734601 pattern?
# Try shop-specific pscube path patterns
for uid in ["c748905", "c748906", "c705500", "c705501"]:
    url = f"https://www.pscube.jp/dedamajyoho-P-townDMMpachi/{uid}/cgi-bin/nc-m03-002.php?cd_ps=2"
    try:
        r = cr.get(url, impersonate="chrome120", timeout=10)
        if r.status_code == 200 and len(r.text) > 100:
            print(f"uid {uid}: status={r.status_code} len={len(r.text)} preview={r.text[:100]}")
    except Exception:
        pass
