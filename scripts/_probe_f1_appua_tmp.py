#!/usr/bin/env python3
import re
from curl_cffi import requests as cr

url = "https://p-town.dmm.com/shops/kyoto/7055/jackpot"
ua = "DMMpachiTown/5.0.0 (Android 14; Mobile)"
r = cr.get(url, impersonate="chrome120", headers={"User-Agent": ua}, timeout=30)
print("status:", r.status_code, "len:", len(r.text))

uids = sorted(set(re.findall(r"dedamajyoho-P-townDMMpachi/([a-z0-9]+)/", r.text)))
print("pscube uids:", uids)

# other patterns
for pat in [r"c\d{6}", r"pscube[_-]?uid['\"]?\s*[:=]\s*['\"]([a-z0-9]+)", r"nc-m0[356]", r"shop_uid", r"machine_data"]:
    ms = re.findall(pat, r.text, re.I)
    if ms:
        print(f"{pat}: {sorted(set(ms))[:15]}")

# save snippet around pscube if any
for kw in ["pscube", "dedamajyoho", "c70", "c73", "c74", "c75"]:
    if kw in r.text.lower():
        idx = r.text.lower().find(kw.lower())
        print(f"\n--- {kw} at {idx} ---")
        print(r.text[max(0,idx-100):idx+200])
