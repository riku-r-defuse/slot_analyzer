#!/usr/bin/env python3
import re
import requests
from bs4 import BeautifulSoup

r = requests.get("https://minpachi.com/f-1/", timeout=20, headers={"User-Agent": "Mozilla/5.0"})
soup = BeautifulSoup(r.text, "lxml")

# Find 台データ row
for tr in soup.find_all("tr"):
    text = tr.get_text()
    if "台データ" in text:
        print("Row:", text.strip()[:200])
        for a in tr.find_all("a", href=True):
            print(f"  link: {a['href']} text={a.get_text(strip=True)}")

# All external links
print("\nAll external links:")
for a in soup.find_all("a", href=True):
    href = a["href"]
    if href.startswith("http") and "minpachi" not in href:
        print(f"  {href} | {a.get_text(strip=True)[:60]}")

# Search page text for pscube, papimo, dmm shop
for kw in ["papimo", "pscube", "p-town", "7055", "dedama", "台データ"]:
    if kw.lower() in r.text.lower():
        idx = r.text.lower().find(kw.lower())
        print(f"\n{kw} found at {idx}: ...{r.text[max(0,idx-80):idx+120]}...")
