#!/usr/bin/env python3
import re
import requests
from bs4 import BeautifulSoup

# Get tag from article
r = requests.get("https://min-repo.com/2994966/", timeout=20, headers={"User-Agent": "Mozilla/5.0"})
tags = re.findall(r"/tag/([^/\"']+)/", r.text)
print("Article tags:", sorted(set(tags)))

# Try each tag
for tag in sorted(set(tags)):
    url = f"https://min-repo.com/tag/{tag}/"
    r2 = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    soup = BeautifulSoup(r2.text, "html.parser")
    articles = soup.select("article.post")
    print(f"  {tag!r}: articles={len(articles)}, status={r2.status_code}")
    # find last page
    last = soup.select_one(".page-numbers.last, a.page-numbers")
    pages = re.findall(r"/page/(\d+)/", r2.text)
    print(f"    pages found: {sorted(set(pages), key=int)[-3:] if pages else 'none'}")

# minpachi link
m = re.search(r"minpachi\.com/([^/\"']+)", r.text)
print("minpachi slug:", m.group(1) if m else "none")
