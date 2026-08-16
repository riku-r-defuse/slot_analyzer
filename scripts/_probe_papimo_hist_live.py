#!/usr/bin/env python3
"""Live-probe PAPIMO dai detail for sequential BIG/REG history endpoints."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import CurlCffiClient

OUT_DIR = PROJECT_ROOT / "_probe_detail"
PROFILE = PROJECT_ROOT / "data" / "playwright_profile"

# Candidate history / graph API shapes to probe after discover
CANDIDATE_SUFFIXES = [
    "hit/history/{dai}/",
    "hit/history/{dai}/{ymd}/",
    "hit/hist/{dai}/",
    "hit/hist/{dai}/{ymd}/",
    "hit/bonus_history/{dai}/",
    "hit/bonus_hist/{dai}/",
    "hit/graph_data/{dai}/",
    "hit/graph_data/{dai}/{ymd}/",
    "hit/graph/{dai}/",
    "hit/graph/{dai}/{ymd}/",
    "hit/datas/{dai}/",
    "hit/datas/{dai}/{ymd}/",
    "hit/slump_data/{dai}/",
    "hit/slump_data/{dai}/{ymd}/",
    "hit/view/{dai}/{ymd}/history/",
    "hit/view/{dai}/history/",
    "hit/ajax_history/{dai}/",
    "hit/ajax_graph/{dai}/",
]


def warm_cookies(store_code: str, client: CurlCffiClient) -> None:
    url = f"https://papimo.jp/h/{store_code}/hit/top/"
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=True,
            locale="ja-JP",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()
        print(f"[warm] {url}", flush=True)
        page.goto(url, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(2500)
        html = page.content()
        if "Human Verification" in html:
            context.close()
            raise RuntimeError("PAPIMO Human Verification in browser")
        cookies = context.cookies("https://papimo.jp")
        context.close()
    for cookie in cookies:
        client._session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie.get("domain") or ".papimo.jp",
            path=cookie.get("path") or "/",
        )
    print(f"[warm] cookies={len(cookies)}", flush=True)


def extract_dom_facts(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    facts: dict = {
        "title": soup.title.get_text(strip=True) if soup.title else None,
        "table_history": len(soup.select("table.history")),
        "big_nodes": len(soup.select(".big")),
        "reg_nodes": len(soup.select(".reg")),
        "history_ids": sorted(
            {n.get("id") for n in soup.select("[id*='history']") if n.get("id")}
        ),
        "graph_ids": sorted(
            {n.get("id") for n in soup.select("[id*='graph']") if n.get("id")}
        ),
        "img_slp": [
            img.get("src")
            for img in soup.select("img[src*='slp'], img[src*='hit_graph']")
        ][:20],
        "ajax_urls": re.findall(r"url\s*:\s*['\"]([^'\"]+)['\"]", html),
        "hit_paths": sorted(set(re.findall(r"/h/\d+/hit/[a-zA-Z0-9_./%-]+", html))),
        "json_key_hits": {
            k: (k in html)
            for k in (
                "historyDatas",
                "graphDatas",
                "nmk_status",
                "Hist",
                "HistCount",
                "bonusId",
                "BB",
                "RB",
            )
        },
        "commented_history_tabs": "tab-history" in html,
        "data_table": None,
        "body_text_keywords": {},
    }
    table = soup.select_one("table.data")
    if table:
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        rows = []
        for row in table.select("tbody tr"):
            rows.append([td.get_text(" ", strip=True) for td in row.find_all("td")])
        facts["data_table"] = {"headers": headers, "rows": rows}
    text = soup.get_text(" ", strip=True)
    for kw in ("大当り履歴", "ボーナス履歴", "特賞履歴", "BB", "RB", "BIG", "REG", "スルー"):
        facts["body_text_keywords"][kw] = kw in text
    # Colored bonus markers in any table cells
    colored = []
    for el in soup.select("td.big, td.reg, span.big, span.reg, th.big, th.reg, .history-single, .history-multi"):
        colored.append(
            {
                "tag": el.name,
                "class": el.get("class"),
                "text": el.get_text(strip=True)[:80],
            }
        )
    facts["colored_bonus_cells"] = colored
    return facts


def playwright_capture(url: str, out_prefix: str) -> dict:
    hits: list[dict] = []
    html = ""
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=True,
            locale="ja-JP",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        def on_response(resp) -> None:
            u = resp.url
            ct = (resp.headers.get("content-type") or "").lower()
            interesting = any(
                k in u.lower()
                for k in (
                    "hist",
                    "graph",
                    "slp",
                    "slump",
                    "bonus",
                    "ajax",
                    "json",
                    "data",
                    "hit/",
                    "csv",
                )
            )
            if not interesting and "json" not in ct and "csv" not in ct:
                return
            body_preview = None
            try:
                if "json" in ct or "text" in ct or "javascript" in ct or "csv" in ct:
                    text = resp.text()
                    body_preview = text[:1500]
                elif "image" in ct:
                    body_preview = f"<image {resp.body().__len__()} bytes>"
            except Exception as exc:  # noqa: BLE001
                body_preview = f"<err {exc}>"
            hits.append(
                {
                    "url": u,
                    "status": resp.status,
                    "type": ct,
                    "body_preview": body_preview,
                }
            )

        page.on("response", on_response)
        print(f"[pw] goto {url}", flush=True)
        page.goto(url, wait_until="networkidle", timeout=120000)
        page.wait_for_timeout(3000)
        # Try clicking any history/graph tabs if present
        for sel in (
            "text=履歴",
            "text=大当り履歴",
            "a[href*='history']",
            "#tab-history-index-tab",
            "#tab-graph-today-tab",
            "text=グラフ",
        ):
            try:
                loc = page.locator(sel).first
                if loc.count() and loc.is_visible():
                    print(f"[pw] click {sel}", flush=True)
                    loc.click(timeout=2000)
                    page.wait_for_timeout(1500)
            except Exception:
                pass
        html = page.content()
        context.close()

    html_path = OUT_DIR / f"{out_prefix}.html"
    html_path.write_text(html, encoding="utf-8")
    net_path = OUT_DIR / f"{out_prefix}_network.json"
    net_path.write_text(json.dumps(hits, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[pw] wrote {html_path} ({len(html)}) network={len(hits)}", flush=True)
    return {"html_path": str(html_path), "network_path": str(net_path), "hits": hits, "html": html}


def probe_candidate_urls(client: CurlCffiClient, store: str, dai: str, ymd: str) -> list[dict]:
    results = []
    for tmpl in CANDIDATE_SUFFIXES:
        path = tmpl.format(dai=dai, ymd=ymd)
        url = f"https://papimo.jp/h/{store}/{path}"
        try:
            resp = client.get(url)
            text = resp.text
            status = resp.status_code
        except Exception as exc:  # noqa: BLE001
            results.append({"url": url, "error": str(exc)})
            continue
        snippet = re.sub(r"\s+", " ", text[:300])
        interesting = any(
            k in text
            for k in ("historyDatas", "nmk_status", "Hist", "BIG", "REG", "BB", "table.history", "class=\"big\"")
        )
        results.append(
            {
                "url": url,
                "status": status,
                "len": len(text),
                "interesting": interesting,
                "snippet": snippet,
                "content_type": resp.headers.get("content-type"),
            }
        )
        print(f"[cand] {status} {len(text):6d} interesting={interesting} {url}", flush=True)
    return results


def find_karakuri_dai(client: CurlCffiClient, store: str, rate_suffix: str) -> tuple[str, str] | None:
    """Return (machine_id, first_dai) for からくりサーカス2 if present."""
    # Prefer known machine ids from prior probes
    for machine_id in ("226060000", "226050001"):
        url = f"https://papimo.jp/h/{store}/hit/index_sort/{machine_id}/{rate_suffix}/"
        try:
            html = client.get(url).text
        except Exception:
            continue
        soup = BeautifulSoup(html, "lxml")
        title = soup.title.get_text(strip=True) if soup.title else ""
        if "からくり" not in title and "からくり" not in html:
            # still try scan names
            names = [p.get_text(strip=True) for p in soup.select("p.name")]
            if not any("からくり" in n for n in names):
                continue
        table = soup.select_one("table.sort-data")
        if not table:
            continue
        for row in table.select("tbody tr"):
            cells = [c.get_text(strip=True) for c in row.find_all("td")]
            if cells and cells[0].isdigit():
                print(f"[find] machine={machine_id} dai={cells[0]} title={title}", flush=True)
                return machine_id, cells[0]
    # Fallback: search index
    idx = f"https://papimo.jp/h/{store}/hit/index_machine/{rate_suffix}/"
    html = client.get(idx).text
    for m in re.finditer(r"/hit/index_sort/(\d+)/" + re.escape(rate_suffix), html):
        mid = m.group(1)
        # get context for name
        start = max(0, m.start() - 200)
        end = min(len(html), m.end() + 200)
        ctx = html[start:end]
        if "からくり" in ctx:
            url = f"https://papimo.jp/h/{store}/hit/index_sort/{mid}/{rate_suffix}/"
            sort_html = client.get(url).text
            soup = BeautifulSoup(sort_html, "lxml")
            table = soup.select_one("table.sort-data")
            if table:
                for row in table.select("tbody tr"):
                    cells = [c.get_text(strip=True) for c in row.find_all("td")]
                    if cells and cells[0].isdigit():
                        print(f"[find-idx] machine={mid} dai={cells[0]}", flush=True)
                        return mid, cells[0]
    return None


def main() -> int:
    config = load_config()
    shops = config.shops
    shop = shops.get("entertainment_omega_teramachi") or shops.get(
        "amuse_kawaramachi_marutamachi"
    )
    if shop is None or shop.papimo is None:
        shop = next((s for s in shops.values() if s.papimo is not None), None)
    if shop is None or shop.papimo is None:
        print("No papimo shop in config", flush=True)
        return 1

    store = shop.papimo.store_code
    rate = shop.papimo.rates[0]
    print(f"[cfg] shop={shop.key} store={store} rate={rate.rate_suffix}", flush=True)

    client = CurlCffiClient(config.scraping)
    warm_cookies(store, client)

    found = find_karakuri_dai(client, store, rate.rate_suffix)
    if found is None:
        for alt_key in (
            "amuse_kawaramachi_marutamachi",
            "entertainment_omega_teramachi",
        ):
            alt = shops.get(alt_key)
            if alt is None or alt.papimo is None or alt.key == shop.key:
                continue
            print(f"[retry] shop={alt.key}", flush=True)
            warm_cookies(alt.papimo.store_code, client)
            found = find_karakuri_dai(
                client, alt.papimo.store_code, alt.papimo.rates[0].rate_suffix
            )
            if found:
                shop = alt
                store = alt.papimo.store_code
                break
    if found is None:
        print("[warn] karakuri not found; falling back to omega view 1041", flush=True)
        machine_id, dai = "226060006", "1041"
    else:
        machine_id, dai = found

    view_url = f"https://papimo.jp/h/{store}/hit/view/{dai}"
    print(f"[view] {view_url}", flush=True)

    # curl fetch
    view_html = client.get(view_url).text
    (OUT_DIR / "papimo_hist_live_view.html").write_text(view_html, encoding="utf-8")
    facts = extract_dom_facts(view_html)
    (OUT_DIR / "papimo_hist_live_facts.json").write_text(
        json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: facts[k] for k in ("title", "table_history", "big_nodes", "reg_nodes", "history_ids", "graph_ids", "data_table", "body_text_keywords", "commented_history_tabs")}, ensure_ascii=False, indent=2), flush=True)

    # date from page for candidates
    m = re.search(r"データ更新日時：\s*(\d{4})/(\d{2})/(\d{2})", view_html)
    ymd = f"{m.group(1)}{m.group(2)}{m.group(3)}" if m else "20260719"
    cand = probe_candidate_urls(client, store, dai, ymd)

    # playwright network capture
    pw = playwright_capture(view_url, "papimo_hist_pw")
    pw_facts = extract_dom_facts(pw["html"])

    # Filter network to papimo-owned non-ad
    papimo_net = [
        h
        for h in pw["hits"]
        if "papimo.jp" in h["url"] or "storage.media.papimo.jp" in h["url"]
    ]
    summary = {
        "shop": shop.key,
        "store": store,
        "machine_id": machine_id,
        "dai": dai,
        "view_url": view_url,
        "curl_facts": facts,
        "pw_facts": {
            k: pw_facts[k]
            for k in (
                "title",
                "table_history",
                "big_nodes",
                "reg_nodes",
                "history_ids",
                "graph_ids",
                "data_table",
                "body_text_keywords",
                "img_slp",
                "colored_bonus_cells",
                "ajax_urls",
                "commented_history_tabs",
            )
        },
        "candidate_probes": cand,
        "papimo_network": papimo_net,
    }
    out = OUT_DIR / "papimo_hist_live_report.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {out}", flush=True)
    print(f"[net] papimo network hits: {len(papimo_net)}", flush=True)
    for h in papimo_net:
        print(f"  {h['status']} {h['type'][:40]} {h['url'][:140]}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
