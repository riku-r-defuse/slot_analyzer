#!/usr/bin/env python3
"""Deep DOM extract from saved PAPIMO view / sort HTML for history evidence."""
from __future__ import annotations

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_probe_detail"


def dump_sections(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    # pull script blocks with history comments
    scripts = []
    for s in soup.find_all("script"):
        t = s.string or ""
        if any(k in t for k in ("history", "graph", "tab-", "dragScroll", "BB", "slp")):
            scripts.append(re.sub(r"\s+", "\n", t.strip())[:2500])

    # all ids/classes containing graph/history/data
    interesting_nodes = []
    for el in soup.find_all(True):
        eid = el.get("id") or ""
        classes = " ".join(el.get("class") or [])
        blob = f"{eid} {classes}".lower()
        if any(k in blob for k in ("history", "graph", "slump", "bonus", "hit")):
            interesting_nodes.append(
                {
                    "tag": el.name,
                    "id": eid,
                    "class": classes,
                    "text": el.get_text(" ", strip=True)[:120],
                    "src": (el.get("src") or el.get("href") or "")[:160],
                }
            )

    # Inline CSS history rules excerpt
    css_history = []
    for style in soup.find_all("style"):
        t = style.string or ""
        if "history" in t or ".big" in t:
            for m in re.finditer(r".{0,40}(history|\.big|\.reg).{0,80}", t):
                css_history.append(re.sub(r"\s+", " ", m.group(0)))

    # table.data full
    data = None
    table = soup.select_one("table.data")
    if table:
        data = {
            "headers": [th.get_text(" ", strip=True) for th in table.find_all("th")],
            "rows": [
                [td.get_text(" ", strip=True) for td in row.find_all("td")]
                for row in table.select("tbody tr")
            ],
        }

    # option selects related to BB/RB (sort modes)
    options = []
    for opt in soup.select("option"):
        options.append({"value": opt.get("value"), "text": opt.get_text(strip=True)})

    return {
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "data": data,
        "options": options[:40],
        "interesting_nodes": interesting_nodes[:80],
        "css_history": css_history[:20],
        "scripts": scripts[:6],
        "img_urls": [
            img.get("src")
            for img in soup.select("img")
            if img.get("src") and ("slp" in img["src"] or "hit_graph" in img["src"] or "graph" in img["src"])
        ],
    }


def main() -> int:
    files = [
        "papimo_view_1041_fresh.html",
        "papimo_dai_1041.html",
        "papimo_sort_karakuri.html",
        "papimo_machine_detail.html",
        "papimo_playwright_page.html",
    ]
    report = {}
    for name in files:
        path = OUT / name
        if not path.exists():
            continue
        report[name] = dump_sections(path.read_text(encoding="utf-8", errors="replace"))
    out = OUT / "papimo_hist_dom_deep.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    for name, data in report.items():
        print(f"\n=== {name} ===")
        print("title:", data["title"])
        print("data:", data["data"])
        print("options sample:", data["options"][:12])
        print("interesting_nodes:", len(data["interesting_nodes"]))
        for n in data["interesting_nodes"][:15]:
            print(" ", n)
        print("imgs:", data["img_urls"][:8])
        print("css_history:", data["css_history"][:5])
        print("scripts:", len(data["scripts"]))
        if data["scripts"]:
            print(data["scripts"][0][:600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
