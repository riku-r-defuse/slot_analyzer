#!/usr/bin/env python3
import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from slot_analyzer.config import load_config

COOKIE_RE = re.compile(r"\$\.cookie\('_d2', '([^']+)'")


def fetch(session, url):
    first = session.get(url, timeout=30)
    first.raise_for_status()
    match = COOKIE_RE.search(first.text)
    if match:
        session.cookies.set("_d2", match.group(1), domain=".min-repo.com", path="/")
        second = session.get(url, timeout=30)
        second.raise_for_status()
        return second.text
    return first.text


config = load_config()
session = requests.Session()
session.headers["User-Agent"] = config.scraping.user_agent

url = "https://min-repo.com/2994966/"
html = fetch(session, url)
soup = BeautifulSoup(html, "lxml")

# Summary table
for table in soup.find_all("table"):
    text = table.get_text()
    if "総差枚" in text or "平均差枚" in text:
        print("=== Summary ===")
        for row in table.find_all("tr"):
            cells = [c.get_text(strip=True) for c in row.find_all(["th", "td"])]
            if cells:
                print(cells)

# Machine tables
for table in soup.select("table.kishu, table"):
    headers = [th.get_text(strip=True) for th in table.find_all("th")]
    if not headers:
        continue
    if any(h in headers for h in ["台番", "差枚", "機種"]):
        print(f"\n=== Table headers: {headers} ===")
        for row in table.find_all("tr")[1:6]:
            cells = [td.get_text(strip=True) for td in row.find_all("td")]
            if cells:
                print(cells)
        break

# Count dai numbers
dai_nums = re.findall(r">\s*(\d{3})\s*<", html)
print(f"\n3-digit numbers sample: {sorted(set(dai_nums))[:20]} count={len(set(dai_nums))}")
