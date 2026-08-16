#!/usr/bin/env python3
import re
import requests
from urllib.parse import unquote

url = "https://min-repo.com/tag/f-1/"
r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
print("status:", r.status_code, "len:", len(r.text))

# Find article links
links = re.findall(r'href="(https://min-repo\.com/\d+/)"', r.text)
print("article links:", len(links), "unique:", len(set(links)))
if links:
    print("  first 3:", links[:3])

# Page numbers
pages = re.findall(r"/tag/f-1/page/(\d+)/", r.text)
print("page numbers:", sorted(set(pages), key=int)[-5:] if pages else "none")

# Check for last page
last = re.findall(r'class="page-numbers[^"]*">(\d+)<', r.text)
print("page-numbers:", last)

# Title patterns
titles = re.findall(r'<h2[^>]*><a[^>]*href="[^"]*"[^>]*>([^<]+)</a>', r.text)
print("h2 titles:", len(titles))
if titles:
    print("  sample:", titles[:5])

# Import parser
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from slot_analyzer.parsers.minrepo_parser import find_last_page_number, parse_tag_page

last_page = find_last_page_number(r.text)
print("parser last_page:", last_page)
summaries = parse_tag_page(r.text, shop_key="f1_kyoto_kawaramachi", page_url=url, default_year=2026)
print("parser summaries:", len(summaries))
if summaries:
    s = summaries[0]
    print(f"  latest: {s.date} total={s.total_diff} url={s.detail_url}")
