#!/usr/bin/env python3
"""Download God AT ceiling tool PNGs from wosaru app.js index."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://wosaru.github.io/godkiseki_afdbuBHJca4YDjTz_20260505"
APP_JS = Path(__file__).resolve().parents[1] / "data" / "hyena" / "tmp_god_at_app.js"
OUT = Path(__file__).resolve().parents[1] / "data" / "hyena" / "extracted" / "god_at_tool"


def load_entries() -> list[dict]:
    text = APP_JS.read_text(encoding="utf-8")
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

    # 奇数ベース = note簡易表と同系（下限寄り）。強い帯探し用キー表。
    setting = "設定混合&奇数ベース想定（集計データをそのまま使用し、ベースは30.8Gを使用）"
    common = {
        "設定": setting,
        "リセットの有無": "非リセット時",
    }

    picks: list[tuple[str, dict]] = [
        ("history_unknown", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "不問"}),
        ("payout_1401_1700", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "1401~1700"}),
        ("payout_1101_1400", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "1101~1400"}),
        ("zone_1481_1600", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "1481~1600", "前回AT出玉": "不問"}),
        ("zone_1401_1480", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "1401~1480", "前回AT出玉": "不問"}),
        ("diff_1000_1499", {**common, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "1000~1499", "前回AT当選ゾーン": "不問", "前回AT出玉": "不問"}),
        ("aka7_payout_1401_1700", {**common, "前回当選契機": "赤7揃い", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "1401~1700"}),
        ("aka7_payout_1101_1400", {**common, "前回当選契機": "赤7揃い", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "1101~1400"}),
        ("aka7_zone_201_300", {**common, "前回当選契機": "赤7揃い", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "201~300", "前回AT出玉": "不問"}),
        ("setting1_unknown", {"設定": "設定1相当（集計データに設定１補正をかけ、ベースは30.8Gを使用）", **{k: v for k, v in common.items() if k != "設定"}, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "不問"}),
        ("even_unknown", {"設定": "設定混合&偶数ベース想定（集計データをそのまま使用し、ベースは34.3Gを使用）", **{k: v for k, v in common.items() if k != "設定"}, "前回当選契機": "赤7揃い以外", "前回AT終了時差枚数": "不問", "前回AT当選ゾーン": "不問", "前回AT出玉": "不問"}),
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
