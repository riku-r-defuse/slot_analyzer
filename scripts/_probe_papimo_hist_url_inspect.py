#!/usr/bin/env python3
"""Inspect promising PAPIMO URLs that returned 200 for history-like content."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

OUT = PROJECT_ROOT / "_probe_detail"


def analyze(name: str, html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    # sequence markers
    bigs = soup.select(".big, td.big, span.big")
    regs = soup.select(".reg, td.reg, span.reg")
    hist_tables = soup.select("table.history")
    # any list/table that looks like ordered hits
    candidate_tables = []
    for t in soup.select("table"):
        headers = [th.get_text(" ", strip=True) for th in t.find_all("th")]
        classes = " ".join(t.get("class") or [])
        first_rows = []
        for row in t.select("tr")[:6]:
            first_rows.append([c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])])
        if any(
            k in " ".join(headers) + classes
            for k in ("履歴", "history", "BB", "RB", "BIG", "REG", "ボーナス", "出玉")
        ) or "history" in classes:
            candidate_tables.append(
                {"class": classes, "headers": headers, "rows": first_rows}
            )

    ids = sorted({n.get("id") for n in soup.select("[id]") if n.get("id")})
    graphish = [i for i in ids if any(k in i.lower() for k in ("hist", "graph", "slump", "tab"))]

    # Look for sequences of numbered hits in text
    text = soup.get_text("\n", strip=True)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    hist_lines = [
        ln
        for ln in lines
        if any(k in ln for k in ("BIG", "REG", "BB", "RB", "履歴", "特賞", "ボーナス", "単発", "連荘"))
    ][:40]

    # Compare whether path segment history changes title or nav
    active_nav = [a.get_text(" ", strip=True) for a in soup.select("li.active a, .active")]

    return {
        "name": name,
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "len": len(html),
        "table_history": len(hist_tables),
        "big": [{"text": b.get_text(strip=True), "class": b.get("class")} for b in bigs[:20]],
        "reg": [{"text": r.get_text(strip=True), "class": r.get("class")} for r in regs[:20]],
        "candidate_tables": candidate_tables,
        "graphish_ids": graphish,
        "hist_lines": hist_lines,
        "active_nav": active_nav[:20],
        "body_has": {
            k: k in text
            for k in ("大当り履歴", "履歴", "tab-history", "history-graph", "単発", "連荘")
        },
        "interesting_nodes": [
            {
                "tag": el.name,
                "id": el.get("id"),
                "class": el.get("class"),
                "text": el.get_text(" ", strip=True)[:100],
            }
            for el in soup.select("[id*='history'], [class*='history'], .big, .reg, table.history")
        ][:30],
    }


def main() -> int:
    config = load_config()
    client = CurlCffiClient(config.scraping)
    store = "00061922"
    dai = "1213"
    mid = "226060000"
    ymd = "20260719"
    rate = "1-21.73-1513594"  # newer from live index

    urls = {
        "view": f"https://papimo.jp/h/{store}/hit/view/{dai}",
        "view_ymd": f"https://papimo.jp/h/{store}/hit/view/{dai}/{ymd}/",
        "view_ymd_history": f"https://papimo.jp/h/{store}/hit/view/{dai}/{ymd}/history/",
        "view_history": f"https://papimo.jp/h/{store}/hit/view/{dai}/history/",
        "sort_mode_2": f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate}/2/0/0/1",
        "sort_mode_3": f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate}/3/0/0/1",
        "sort_default": f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate}/",
    }

    results = {}
    for name, url in urls.items():
        print(f"GET {name} {url}", flush=True)
        try:
            resp = client.get(url)
            html = resp.text
            (OUT / f"papimo_hist_url_{name}.html").write_text(html, encoding="utf-8")
            info = analyze(name, html)
            info["url"] = url
            info["status"] = resp.status_code
            info["final_url"] = str(resp.url) if hasattr(resp, "url") else url
            results[name] = info
            print(
                f"  status={resp.status_code} len={len(html)} "
                f"history_table={info['table_history']} big={len(info['big'])} "
                f"reg={len(info['reg'])} hist_lines={info['hist_lines'][:5]}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            results[name] = {"url": url, "error": str(exc)}
            print(f"  ERR {exc}", flush=True)

    # Diff view vs view_ymd_history: are they same page?
    if "view_ymd" in results and "view_ymd_history" in results:
        a = (OUT / "papimo_hist_url_view_ymd.html").read_text(encoding="utf-8")
        b = (OUT / "papimo_hist_url_view_ymd_history.html").read_text(encoding="utf-8")
        results["_diff_view_vs_history"] = {
            "same_len": len(a) == len(b),
            "equal": a == b,
            "len_a": len(a),
            "len_b": len(b),
            # rough hash of data table section
            "data_a": results["view_ymd"].get("candidate_tables"),
            "data_b": results["view_ymd_history"].get("candidate_tables"),
        }

    # Inspect sort mode options: mode 2 might be graph list showing mini histories?
    for name in ("sort_mode_2", "sort_default", "sort_mode_3"):
        path = OUT / f"papimo_hist_url_{name}.html"
        if not path.exists():
            continue
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "lxml")
        # Look for mini history cells in sort table
        cells = []
        for td in soup.select("td")[:80]:
            cls = " ".join(td.get("class") or [])
            txt = td.get_text(" ", strip=True)[:80]
            if any(k in cls.lower() + txt for k in ("graph", "hist", "big", "reg", "BB", "RB")):
                imgs = [i.get("src") for i in td.select("img")]
                cells.append({"class": cls, "text": txt, "imgs": imgs[:3]})
        results.setdefault(name, {})["sort_cells_sample"] = cells[:25]
        # selected option
        sel = soup.select_one("select option[selected], select#SelectSort option[selected]")
        results[name]["selected_option"] = (
            {"value": sel.get("value"), "text": sel.get_text(strip=True)} if sel else None
        )
        all_opts = [
            {"value": o.get("value"), "text": o.get_text(strip=True)}
            for o in soup.select("select option")
        ]
        results[name]["all_options"] = all_opts

    out = OUT / "papimo_hist_url_analysis.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
