#!/usr/bin/env python3
"""Investigate whether PAPIMO exposes per-hit BIG/REG history."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

FILES = [
    "_probe_detail/papimo_machine_detail.html",
    "_probe_detail/papimo_dai_1041.html",
    "_probe_detail/papimo_view_1041_fresh.html",
    "_probe_detail/papimo_playwright_page.html",
    "_probe_detail/papimo_sort_karakuri.html",
    "_probe_detail/papimo_omega.html",
    "_probe_detail/papimo_slump_sort.html",
    "_probe_detail/amuse_papimo_hit.html",
]


def summarize_file(rel: str) -> dict:
    path = PROJECT_ROOT / rel
    if not path.exists():
        return {"file": rel, "missing": True}
    html = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "lxml")
    hist_tables = soup.select("table.history")
    hist_rows: list[str] = []
    for t in hist_tables[:2]:
        for r in t.select("tr")[:8]:
            hist_rows.append(r.get_text(" | ", strip=True)[:200])

    bigs = soup.select(".big, td.big, span.big, th.big")
    regs = soup.select(".reg, td.reg, span.reg, th.reg")
    history_ids = sorted(
        {
            n.get("id")
            for n in soup.select("[id*='history'], [id*='History']")
            if n.get("id")
        }
    )
    history_classes = sorted(
        {
            c
            for n in soup.select("[class*='history'], [class*='History']")
            for c in (n.get("class") or [])
            if "history" in c.lower()
        }
    )
    ajax_urls = re.findall(r"url\s*:\s*['\"]([^'\"]+)['\"]", html)
    hit_paths = sorted(set(re.findall(r"/h/\d+/hit/[a-zA-Z0-9_./%-]+", html)))
    slp_paths = sorted(set(re.findall(r"/h/slp/[^\"'\s<>]+", html)))
    hit_graph = sorted(
        set(re.findall(r"https?://[^\"'\s]+hit_graph[^\"'\s]+", html))
        | set(re.findall(r"/hit_graph/[^\"'\s]+", html))
    )

    data_table = soup.select_one("table.data")
    data_headers = []
    data_rows = []
    if data_table:
        data_headers = [
            th.get_text(" ", strip=True) for th in data_table.find_all("th")
        ]
        for row in data_table.select("tbody tr")[:5]:
            data_rows.append(
                [td.get_text(" ", strip=True) for td in row.find_all("td")]
            )

    # Look for bonus markers in text
    bonus_mentions = []
    for kw in ("大当り履歴", "ボーナス履歴", "BB", "RB", "BIG", "REG", "特賞"):
        if kw in html:
            # context snippets around first few
            for m in re.finditer(re.escape(kw), html):
                if len(bonus_mentions) >= 8:
                    break
                start = max(0, m.start() - 40)
                end = min(len(html), m.end() + 60)
                snippet = re.sub(r"\s+", " ", html[start:end])
                bonus_mentions.append(snippet)

    # JSON-ish embedded arrays near history keywords
    json_keys = {}
    for key in (
        "historyDatas",
        "graphDatas",
        "slumpDatas",
        "nmk_status",
        "Hist",
        "HistCount",
        "bb_count",
        "bonusId",
    ):
        json_keys[key] = key in html

    # Nav tabs on dai detail
    tabs = [
        a.get_text(" ", strip=True)
        for a in soup.select("ul.nav a, ul.tab a, .ttl-page a, .nav-tabs a")
    ][:30]

    # Script blocks that look like data
    script_data_hits = []
    for script in soup.find_all("script"):
        text = script.string or ""
        if not text:
            continue
        if any(
            k in text
            for k in (
                "history",
                "History",
                "graphDatas",
                "datas",
                "BB",
                "REG",
                "bonus",
            )
        ):
            clean = re.sub(r"\s+", " ", text.strip())
            if len(clean) > 40:
                script_data_hits.append(clean[:300])

    return {
        "file": rel,
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "len": len(html),
        "table_history_count": len(hist_tables),
        "table_history_rows_sample": hist_rows,
        "big_count": len(bigs),
        "reg_count": len(regs),
        "big_texts": [b.get_text(strip=True)[:40] for b in bigs[:10]],
        "reg_texts": [r.get_text(strip=True)[:40] for r in regs[:10]],
        "history_ids": history_ids,
        "history_classes": history_classes,
        "ajax_urls": ajax_urls,
        "hit_paths": hit_paths[:50],
        "slp_paths": slp_paths[:20],
        "hit_graph": hit_graph[:10],
        "data_headers": data_headers,
        "data_rows": data_rows,
        "tabs": tabs,
        "json_keys_present": json_keys,
        "bonus_mentions": bonus_mentions[:8],
        "script_data_hits": script_data_hits[:12],
    }


def main() -> int:
    results = [summarize_file(f) for f in FILES]
    out = PROJECT_ROOT / "_probe_detail" / "papimo_hist_probe_summary.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    for r in results:
        if r.get("missing"):
            print(f"MISSING {r['file']}")
            continue
        print(
            f"\n=== {r['file']} ===\n"
            f"title={r['title']}\n"
            f"table.history={r['table_history_count']} "
            f".big={r['big_count']} .reg={r['reg_count']}\n"
            f"history_ids={r['history_ids']}\n"
            f"history_classes={r['history_classes']}\n"
            f"data_headers={r['data_headers']}\n"
            f"ajax={r['ajax_urls']}\n"
            f"hit_paths={r['hit_paths'][:15]}\n"
            f"json_keys={r['json_keys_present']}\n"
            f"tabs={r['tabs'][:15]}\n"
            f"big_texts={r['big_texts']}\n"
            f"reg_texts={r['reg_texts']}\n"
            f"hist_rows={r['table_history_rows_sample'][:5]}\n"
            f"scripts={len(r['script_data_hits'])}"
        )
        for s in r["script_data_hits"][:4]:
            print("  SCRIPT:", s[:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
