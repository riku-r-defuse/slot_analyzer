#!/usr/bin/env python3
"""Compare trailing /history URL and probe a pachinko view for history tables."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

OUT = PROJECT_ROOT / "_probe_detail"


def main() -> int:
    a = (OUT / "papimo_hist_url_view_ymd.html").read_text(encoding="utf-8")
    b = (OUT / "papimo_hist_url_view_ymd_history.html").read_text(encoding="utf-8")

    def norm(s: str) -> str:
        s = re.sub(r"tk=[^\"&]+", "tk=X", s)
        s = re.sub(r"\?\d{7,}", "?TS", s)
        return s

    print("equal", a == b, "len", len(a), len(b), "norm_equal", norm(a) == norm(b))

    config = load_config()
    client = CurlCffiClient(config.scraping)
    store = "00061922"
    rate = "0-4-1513593"
    idx = client.get(f"https://papimo.jp/h/{store}/hit/index_machine/{rate}/").text
    soup = BeautifulSoup(idx, "lxml")
    link = soup.select_one("a[href*='index_sort']")
    if not link:
        print("no pachinko link")
        return 1
    href = link.get("href", "")
    print("pachinko link", href)
    name = link.get_text(" ", strip=True)[:60].encode("utf-8", "replace").decode("utf-8")
    print("name_bytes", name.encode("unicode_escape").decode())
    m = re.search(r"index_sort/(\d+)/", href)
    mid = m.group(1) if m else "?"
    sort_url = href if href.startswith("http") else f"https://papimo.jp{href}"
    sort = client.get(sort_url).text
    st = BeautifulSoup(sort, "lxml")
    view_link = st.select_one("a[href*='/hit/view/']")
    dai = None
    if view_link:
        dm = re.search(r"/view/(\d+)", view_link.get("href", ""))
        dai = dm.group(1) if dm else None
    if not dai:
        row = st.select_one("table.sort-data tbody tr td")
        dai = row.get_text(strip=True) if row else None
    print("dai", dai, "mid", mid)
    if not dai:
        return 1
    html = client.get(f"https://papimo.jp/h/{store}/hit/view/{dai}").text
    (OUT / "papimo_hist_pachinko_view.html").write_text(html, encoding="utf-8")
    s2 = BeautifulSoup(html, "lxml")
    print("title", (s2.title.get_text(strip=True) if s2.title else None))
    print("table.history", len(s2.select("table.history")))
    print(".big", len(s2.select(".big")), ".reg", len(s2.select(".reg")))
    print("history ids", [n.get("id") for n in s2.select("[id*='history']")])
    headers = None
    rows = None
    dt = s2.select_one("table.data")
    if dt:
        headers = [th.get_text(" ", strip=True) for th in dt.find_all("th")]
        rows = []
        for row in dt.select("tbody tr")[:3]:
            rows.append([td.get_text(" ", strip=True) for td in row.find_all("td")])
        print("headers", headers)
        print("rows", rows)
    text = s2.get_text(" ", strip=True)
    kw_hits = {
        kw: (kw in text)
        for kw in ["大当り履歴", "履歴", "連荘", "単発", "BIG", "REG", "BB", "RB", "特図"]
    }
    print("kw", kw_hits)
    summary = {
        "dai": dai,
        "mid": mid,
        "table_history": len(s2.select("table.history")),
        "big": len(s2.select(".big")),
        "reg": len(s2.select(".reg")),
        "history_ids": [n.get("id") for n in s2.select("[id*='history']")],
        "headers": headers,
        "rows": rows,
        "kw": kw_hits,
        "view_ymd_history_norm_equal": norm(a) == norm(b),
        "view_len_diff": abs(len(a) - len(b)),
    }
    (OUT / "papimo_hist_pachinko_summary.json").write_text(
        __import__("json").dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("wrote summary")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
