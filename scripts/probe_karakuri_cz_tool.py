#!/usr/bin/env python3
"""Probe Wasaru karakuri2 CZ tool app.js for image paths."""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

URL = "https://wosaru.github.io/karakuri2_CZ_CacgPKuXwrV4wNGx_20260812/app.js"
BASE = "https://wosaru.github.io/karakuri2_CZ_CacgPKuXwrV4wNGx_20260812/"


def main() -> None:
    text = urllib.request.urlopen(URL).read().decode("utf-8")
    out = Path(__file__).resolve().parents[1] / "data" / "hyena" / "tmp_karakuri_cz_app.js"
    out.write_text(text, encoding="utf-8")

    entries: list[dict] = []
    for block in re.findall(r"\{[^{}]+\}", text):
        if '"src"' not in block:
            continue
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            continue
        entries.append(obj)

    print(f"entries: {len(entries)}")
    if entries:
        print("keys:", list(entries[0].keys()))
        print("sample:", entries[1])

    for e in entries:
        thru = e.get("スルー回数")
        if thru == "1":
            print("through1:", e.get("src"), e)
            break

    filt = [
        e
        for e in entries
        if e.get("スルー回数") == "1"
        and e.get("リセットの有無") == "非リセット"
        and e.get("上位の有無") == "上位後以外"
        and e.get("設定") == "設定混合"
        and e.get("前回AT終了時差枚") == "不明"
        and e.get("前回AT当選ゾーン") == "不明"
        and e.get("前回AT出玉") == "不明"
    ]
    print(f"cz1 simple filter: {len(filt)}")
    for e in filt[:5]:
        print(e.get("src"))


if __name__ == "__main__":
    main()
