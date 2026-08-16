#!/usr/bin/env python3
import re
import requests
from bs4 import BeautifulSoup

r = requests.get("https://minpachi.com/f-1/", timeout=20, headers={"User-Agent": "Mozilla/5.0"})
print("status:", r.status_code, "len:", len(r.text))

# Extract useful info
for pat, name in [
    (r"papimo\.jp/h/(\d{8})", "papimo"),
    (r"p-town\.dmm\.com/shops/kyoto/(\d+)", "ptown"),
    (r"pscube[^\"']*?([a-z]\d{6})", "pscube"),
    (r"(\d+)台", "slots"),
    (r"(\d+\.?\d*)円", "yen"),
    (r"(\d+)枚", "mai"),
]:
    ms = re.findall(pat, r.text)
    if ms:
        print(f"{name}: {sorted(set(ms))[:10]}")

soup = BeautifulSoup(r.text, "html.parser")
title = soup.select_one("h1, .entry-title, title")
print("title:", title.get_text(strip=True) if title else "?")

# Find external links
for a in soup.find_all("a", href=True):
    href = a["href"]
    if "papimo" in href or "p-town" in href or "pscube" in href:
        print(f"link: {href} | {a.get_text(strip=True)[:50]}")
