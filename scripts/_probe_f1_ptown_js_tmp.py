#!/usr/bin/env python3
import re
import requests

r = requests.get("https://p-town.dmm.com/shops/kyoto/7055", timeout=20, headers={"User-Agent": "Mozilla/5.0"})

patterns = [
    r"pscube[_-]?uid['\"]?\s*[:=]\s*['\"]([a-z0-9]+)['\"]",
    r"dedamajyoho[^\"']*/([a-z0-9]+)/",
    r"shop[_-]?id['\"]?\s*[:=]\s*['\"]?(\d+)",
    r"c\d{6}",
    r"pscubeUid",
    r"jackpot",
    r"dedama",
    r"machine",
]
for pat in patterns:
    ms = re.findall(pat, r.text, re.I)
    if ms:
        print(f"{pat}: {sorted(set(ms))[:10]}")

# Find script blocks with shop config
scripts = re.findall(r"<script[^>]*>(.*?)</script>", r.text, re.DOTALL)
for i, s in enumerate(scripts):
    if any(k in s for k in ["7055", "pscube", "dedama", "jackpot", "c7"]):
        print(f"\n=== script {i} ({len(s)} chars) ===")
        print(s[:800])

# Try jackpot with curl_cffi
try:
    from curl_cffi import requests as cr
    r2 = cr.get(
        "https://p-town.dmm.com/shops/kyoto/7055/jackpot",
        impersonate="chrome",
        timeout=20,
    )
    uids = re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r2.text)
    print(f"\ncurl_cffi jackpot uids: {uids}")
    print(f"len={len(r2.text)} app={'アプリ' in r2.text}")
except Exception as e:
    print(f"curl_cffi error: {e}")
