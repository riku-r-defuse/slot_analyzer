#!/usr/bin/env python3
"""Curl-only PAPIMO history endpoint probe (no playwright)."""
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


def extract_dom_facts(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.data")
    data_table = None
    if table:
        data_table = {
            "headers": [th.get_text(" ", strip=True) for th in table.find_all("th")],
            "rows": [
                [td.get_text(" ", strip=True) for td in row.find_all("td")]
                for row in table.select("tbody tr")
            ],
        }
    # Extract visible section headings / nav around machine panel
    headings = [h.get_text(" ", strip=True) for h in soup.select("h1,h2,h3,.ttl-page,.l_line")]
    imgs = [img.get("src") for img in soup.select("img[src*='slp'], img[src*='hit_graph']")]
    # Find any script src on papimo media for further fetching
    scripts = [s.get("src") for s in soup.select("script[src]") if s.get("src")]
    return {
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "len": len(html),
        "table_history": len(soup.select("table.history")),
        "big": len(soup.select(".big")),
        "reg": len(soup.select(".reg")),
        "history_ids": sorted({n.get("id") for n in soup.select("[id*='history']") if n.get("id")}),
        "graph_ids": sorted({n.get("id") for n in soup.select("[id*='graph']") if n.get("id")}),
        "data_table": data_table,
        "headings": headings[:40],
        "imgs": imgs[:30],
        "ajax": re.findall(r"url\s*:\s*['\"]([^'\"]+)['\"]", html),
        "hit_paths": sorted(set(re.findall(r"/h/\d+/hit/[a-zA-Z0-9_./%-]+", html))),
        "scripts": scripts[:40],
        "has_tab_history_comment": "tab-history" in html,
        "json_keys": {k: k in html for k in ("historyDatas", "graphDatas", "nmk_status", "Hist", "bonusId")},
        "body_kw": {
            k: (k in soup.get_text(" ", strip=True))
            for k in ("大当り履歴", "ボーナス履歴", "特賞", "BB", "RB", "BIG", "REG", "スルー", "最終スタート")
        },
    }


def resolve_rate(client: CurlCffiClient, store: str, preferred: str) -> str:
    url = f"https://papimo.jp/h/{store}/hit/index_machine/{preferred}/"
    html = client.get(url).text
    if "index_sort/" in html and "Human Verification" not in html:
        # ok if has machines
        if re.search(r"/hit/index_sort/\d+/" + re.escape(preferred), html):
            return preferred
    found = list(dict.fromkeys(re.findall(r"/hit/index_machine/([^/\"']+)/?", html)))
    print(f"[rate] preferred={preferred} candidates={found[:10]}", flush=True)
    for suf in found:
        if suf.startswith("1-"):
            return suf
    return preferred


def find_karakuri(client: CurlCffiClient, store: str, rate: str) -> tuple[str, str] | None:
    idx = f"https://papimo.jp/h/{store}/hit/index_machine/{rate}/"
    html = client.get(idx).text
    (OUT / "papimo_hist_curl_index.html").write_text(html, encoding="utf-8")
    if "Human Verification" in html:
        raise RuntimeError("WAF Human Verification")
    # Prefer links whose nearby text contains からくり
    soup = BeautifulSoup(html, "lxml")
    for a in soup.select("a[href*='index_sort/']"):
        href = a.get("href", "")
        name = a.get_text(" ", strip=True)
        if "からくり" not in name and "からくり" not in str(a):
            continue
        m = re.search(r"/hit/index_sort/(\d+)/", href)
        if not m:
            continue
        mid = m.group(1)
        sort_url = f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate}/"
        sort_html = client.get(sort_url).text
        (OUT / "papimo_hist_curl_sort.html").write_text(sort_html, encoding="utf-8")
        st = BeautifulSoup(sort_html, "lxml")
        table = st.select_one("table.sort-data")
        if not table:
            continue
        for row in table.select("tbody tr"):
            cells = [c.get_text(strip=True) for c in row.find_all("td")]
            if cells and cells[0].isdigit():
                print(f"[find] {name[:40]} mid={mid} dai={cells[0]}", flush=True)
                return mid, cells[0]
    # fallback known ids
    for mid in ("226060000",):
        sort_url = f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate}/"
        sort_html = client.get(sort_url).text
        if "からくり" not in sort_html:
            continue
        st = BeautifulSoup(sort_html, "lxml")
        table = st.select_one("table.sort-data")
        if table:
            for row in table.select("tbody tr"):
                cells = [c.get_text(strip=True) for c in row.find_all("td")]
                if cells and cells[0].isdigit():
                    return mid, cells[0]
    return None


def main() -> int:
    config = load_config()
    shop = config.shops["entertainment_omega_teramachi"]
    assert shop.papimo
    store = shop.papimo.store_code
    client = CurlCffiClient(config.scraping)

    # smoke
    top = client.get(f"https://papimo.jp/h/{store}/hit/top/").text
    print(f"[top] len={len(top)} waf={'Human Verification' in top}", flush=True)
    if "Human Verification" in top:
        return 2

    rate = resolve_rate(client, store, shop.papimo.rates[0].rate_suffix)
    print(f"[rate] using {rate}", flush=True)
    found = find_karakuri(client, store, rate)
    if not found:
        print("[warn] karakuri missing; use 1041", flush=True)
        mid, dai = "226060006", "1041"
    else:
        mid, dai = found

    view_url = f"https://papimo.jp/h/{store}/hit/view/{dai}"
    html = client.get(view_url).text
    (OUT / "papimo_hist_curl_view.html").write_text(html, encoding="utf-8")
    facts = extract_dom_facts(html)
    print(json.dumps(facts, ensure_ascii=False, indent=2), flush=True)

    m = re.search(r"データ更新日時：\s*(\d{4})/(\d{2})/(\d{2})", html)
    ymd = f"{m.group(1)}{m.group(2)}{m.group(3)}" if m else "20260719"

    candidates = [
        f"/h/{store}/hit/history/{dai}/",
        f"/h/{store}/hit/history/{dai}/{ymd}/",
        f"/h/{store}/hit/hist/{dai}/",
        f"/h/{store}/hit/graph_data/{dai}/",
        f"/h/{store}/hit/graph_data/{dai}/{ymd}/",
        f"/h/{store}/hit/datas/{dai}/",
        f"/h/{store}/hit/ajax_history/{dai}/",
        f"/h/{store}/hit/view/{dai}/{ymd}/",
        f"/h/{store}/hit/view/{dai}/{ymd}/history/",
        f"/h/slp/{store}/{dai}/{mid}/{ymd}/43/0/18.png",
        f"/h/{store}/hit/index_sort/{mid}/{rate}/2/0/0/1",  # maybe graph mode?
    ]
    cand_results = []
    for path in candidates:
        url = f"https://papimo.jp{path}"
        try:
            resp = client.get(url)
            text = resp.text if "image" not in (resp.headers.get("content-type") or "") else ""
            ct = resp.headers.get("content-type")
            interesting = any(
                k in (text or "")
                for k in ("nmk_status", "historyDatas", "Hist", "class=\"big\"", "table.history", "BIG", "REG")
            )
            cand_results.append(
                {
                    "url": url,
                    "status": resp.status_code,
                    "ct": ct,
                    "len": len(resp.content),
                    "interesting": interesting,
                    "snippet": re.sub(r"\s+", " ", (text or "")[:220]),
                }
            )
            print(
                f"[cand] {resp.status_code} {ct} len={len(resp.content)} int={interesting} {url}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            cand_results.append({"url": url, "error": str(exc)})
            print(f"[cand] ERR {url} {exc}", flush=True)

    # Fetch shared CSS/JS assets mentioned in page for history selectors
    asset_hits = []
    for asset in [
        "https://s3-ap-northeast-1.amazonaws.com/storage.media.papimo.jp/css/papimo.jp/css/papimo_hit_pc.css",
        "https://s3-ap-northeast-1.amazonaws.com/storage.media.papimo.jp/css/papimo.jp/css/slump_watcher.css",
    ]:
        try:
            txt = client.get(asset).text
            asset_hits.append(
                {
                    "url": asset,
                    "len": len(txt),
                    "has_table_history": "table.history" in txt or ".history" in txt,
                    "has_big": ".big" in txt,
                    "has_reg": ".reg" in txt,
                    "history_snippets": [
                        re.sub(r"\s+", " ", txt[max(0, m.start() - 30) : m.end() + 80])
                        for m in list(re.finditer(r"history|\\.big|\\.reg", txt, re.I))[:8]
                    ],
                }
            )
        except Exception as exc:  # noqa: BLE001
            asset_hits.append({"url": asset, "error": str(exc)})

    report = {
        "shop": shop.key,
        "store": store,
        "rate": rate,
        "machine_id": mid,
        "dai": dai,
        "view_url": view_url,
        "facts": facts,
        "candidates": cand_results,
        "assets": asset_hits,
    }
    path = OUT / "papimo_hist_curl_report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
