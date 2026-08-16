#!/usr/bin/env python3
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from curl_cffi import requests as cr
from slot_analyzer.config import load_config
from slot_analyzer.pscube_client import build_pscube_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_index

config = load_config()
uid = "c705501"
urls = build_pscube_urls(uid)
shop_url = "https://p-town.dmm.com/shops/kyoto/7055"

session = cr.Session(impersonate="chrome120")
session.get(shop_url, timeout=20)
session.get(urls["root"], timeout=20)

r = session.get(
    urls["machine_index"],
    headers={
        "Referer": shop_url,
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    },
    timeout=20,
)
print("status:", r.status_code)
data = r.json()
models = parse_machine_index(data)
print("models:", len(models))
for m in models[:10]:
    print(f"  bai={m.bai} name={m.machine_name} cd_kisyu={m.cd_kisyu}")

bai_counts = {}
for m in models:
    bai_counts[m.bai] = bai_counts.get(m.bai, 0) + 1
print("bai distribution:", bai_counts)

# Test m05 for first 21.73 model
from slot_analyzer.pscube_client import build_machine_page_urls
from slot_analyzer.parsers.ptown_parser import parse_machine_daily

slot_models = [m for m in models if abs(m.bai - 21.73) < 0.1 or abs(m.bai - 21.7) < 0.1]
print("21.73 models:", len(slot_models))
if slot_models:
    m = slot_models[0]
    view_url, data_url = build_machine_page_urls(uid, machine_name=m.machine_name, bai=m.bai)
    session.get(view_url, headers={"Referer": shop_url}, timeout=20)
    r2 = session.get(data_url, headers={"Referer": view_url, "X-Requested-With": "XMLHttpRequest"}, timeout=20)
    records = parse_machine_daily(r2.json(), shop_key="f1_kyoto_kawaramachi", machine_name=m.machine_name, bai=m.bai, cd_kisyu=m.cd_kisyu, day_offsets=(0,1))
    print(f"sample records for {m.machine_name}: {len(records)}")
    for rec in records[:3]:
        print(f"  {rec.business_date} dai={rec.cd_dai} toku={rec.toku_count}/{rec.toku_ratio}")
