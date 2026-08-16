#!/usr/bin/env python3
"""Download UC2 AT ceiling tool PNGs from wosaru app.js index."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://wosaru.github.io/unicornkakusei_AT_UNebTWMXcwWWUuTw_20260605"
OUT = Path(__file__).resolve().parents[1] / "data" / "hyena" / "extracted" / "uc2_at_tool"


def load_entries() -> list[dict]:
    text = urllib.request.urlopen(f"{BASE}/app.js", timeout=30).read().decode("utf-8")
    chunk = text.split("const data = [", 1)[1].split("];", 1)[0]
    entries: list[dict] = []
    for block in re.findall(r"\{[^{}]+\}", chunk):
        try:
            entries.append(json.loads(block))
        except json.JSONDecodeError:
            continue
    return entries


def match_entry(e: dict, **want: str) -> bool:
    return all(e.get(k) == v for k, v in want.items())


def fetch_png(name: str, dest: Path) -> None:
    url = f"{BASE}/images/{urllib.parse.quote(name)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        return
    urllib.request.urlretrieve(url, dest)
    print(f"  ok {dest.name} ({dest.stat().st_size} bytes)")


def main() -> None:
    entries = load_entries()
    print(f"entries: {len(entries)}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "entries.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    common = {
        "設定": "設定混合",
        "リセットの有無": "非リセット時",
        "前回AT終了時差枚数": "不問",
        "前回AT当選ゾーン": "不問",
        "前回AT出玉": "不問",
    }

    picks: list[tuple[str, dict]] = [
        ("history_unknown", {**common, "スルー回数": "0"}),
        ("through_6", {**common, "スルー回数": "6"}),
        ("through_5", {**common, "スルー回数": "5"}),
        ("reset_unknown", {**common, "リセットの有無": "リセット時", "スルー回数": "0"}),
        ("payout_1401_1800", {**common, "前回AT出玉": "1401~1800", "スルー回数": "0"}),
        ("payout_1001_1400", {**common, "前回AT出玉": "1001~1400", "スルー回数": "0"}),
        ("payout_501_1000", {**common, "前回AT出玉": "501~1000", "スルー回数": "0"}),
        ("zone_1301_1500", {**common, "前回AT当選ゾーン": "1301~1500", "スルー回数": "0"}),
        ("zone_1201_1300", {**common, "前回AT当選ゾーン": "1201~1300", "スルー回数": "0"}),
        ("zone_901_1000", {**common, "前回AT当選ゾーン": "901~1000", "スルー回数": "0"}),
        ("diff_m3500_m3001", {**common, "前回AT終了時差枚数": "-3500~-3001", "スルー回数": "0"}),
        ("diff_m4500_m4001", {**common, "前回AT終了時差枚数": "-4500~-4001", "スルー回数": "0"}),
        ("diff_m2500_m2001", {**common, "前回AT終了時差枚数": "-2500~-2001", "スルー回数": "0"}),
        ("diff_1000_1499", {**common, "前回AT終了時差枚数": "1000~1499", "スルー回数": "0"}),
    ]

    for slug, filt in picks:
        hit = next((e for e in entries if match_entry(e, **filt)), None)
        if not hit:
            print(f"MISSING {slug}: {filt}")
            continue
        print(f"fetch {slug}")
        fetch_png(hit["src"], OUT / f"{slug}.png")


if __name__ == "__main__":
    main()
