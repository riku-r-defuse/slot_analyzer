#!/usr/bin/env python3
"""Generic Wasaru ceiling tool fetcher: app.js entries + selected PNG tables."""
from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_entries(base: str) -> list[dict]:
    text = urllib.request.urlopen(f"{base.rstrip('/')}/app.js", timeout=30).read().decode("utf-8")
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


def fetch_png(base: str, name: str, dest: Path) -> None:
    url = f"{base.rstrip('/')}/images/{urllib.parse.quote(name)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        return
    urllib.request.urlretrieve(url, dest)
    print(f"  ok {dest.name} ({dest.stat().st_size} bytes)")


def through_key(entries: list[dict]) -> str:
    for k in ("スルー回数", "スルー数"):
        if any(k in e for e in entries):
            return k
    return "スルー回数"


def pick_baseline(entries: list[dict], tk: str) -> list[tuple[str, dict]]:
    """Common baseline tables for ceiling tools."""
    keys = set()
    for e in entries:
        keys.update(e.keys())
    reset_key = "リセットの有無"
    setting_vals = sorted({e.get("設定", "") for e in entries})
    setting = setting_vals[0] if setting_vals else "設定混合"
    picks: list[tuple[str, dict]] = []

    def base(**extra: str) -> dict:
        filt: dict[str, str] = {reset_key: "非リセット時", tk: "0", **extra}
        if "設定" in keys:
            filt["設定"] = setting
        for unk in ("前回AT終了時差枚数", "前回AT当選ゾーン", "前回AT出玉", "前回CZ終了時差枚数",
                    "前回CZ当選ゾーン", "前回CZ出玉", "前回AT/CZ終了時差枚数"):
            if unk in keys and unk not in filt:
                filt[unk] = "不問"
        return filt

    picks.append(("history_unknown", base()))
    picks.append(("reset_unknown", {**base(), reset_key: "リセット時"}))

    throughs = sorted({e.get(tk, "") for e in entries}, key=lambda x: int(x) if x.isdigit() else 99)
    for t in throughs:
        if t.isdigit() and int(t) >= 4:
            picks.append((f"through_{t}", base(**{tk: t})))

    # Strong hist bands if present
    for band_key, band_val, slug in [
        ("前回AT出玉", "1001~1400", "payout_1001_1400"),
        ("前回AT出玉", "1401~1800", "payout_1401_1800"),
        ("前回AT当選ゾーン", "1301~1500", "zone_1301_1500"),
        ("前回AT終了時差枚数", "-3500~-3001", "diff_m3500_m3001"),
        ("前回AT終了時差枚数", "-4500~-4001", "diff_m4500_m4001"),
        ("前回CZ出玉", "1001~1400", "payout_1001_1400"),
        ("前回CZ当選ゾーン", "801~900", "zone_801_900"),
    ]:
        if any(band_key in e for e in entries):
            picks.append((slug, base(**{band_key: band_val})))

    return picks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="Wasaru tool base URL")
    ap.add_argument("--out", required=True, help="Output dir under data/hyena/extracted/")
    args = ap.parse_args()

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    entries = load_entries(args.base)
    print(f"entries: {len(entries)}")
    (out / "entries.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")

    tk = through_key(entries)
    for slug, filt in pick_baseline(entries, tk):
        hit = next((e for e in entries if match_entry(e, **filt)), None)
        if not hit:
            print(f"MISSING {slug}")
            continue
        print(f"fetch {slug}")
        fetch_png(args.base, hit["src"], out / f"{slug}.png")


if __name__ == "__main__":
    main()
