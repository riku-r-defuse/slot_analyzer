#!/usr/bin/env python3
"""Download Yoshimune AT/CZ Wasaru tool PNGs (CZスルー回数 + 短縮の有無)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TOOLS = {
    "yoshimune_at_tool": "https://wosaru.github.io/shinuchiyoshimune_at_gR4TtbEAjPDMGByF_20260410",
    "yoshimune_cz_tool": "https://wosaru.github.io/shinuchiyoshimune_cz_62kxk7NMAPcUpCeW_20260410",
}


def fetch_png(base: str, name: str, dest: Path) -> None:
    url = f"{base}/images/{urllib.parse.quote(name)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        return
    try:
        urllib.request.urlretrieve(url, dest)
    except Exception as exc:
        print(f"  FAIL {dest.name}: {exc}")
        return
    print(f"  ok {dest.name}")


def pick_entries(entries: list[dict], **want: str) -> dict | None:
    for e in entries:
        if all(e.get(k) == v for k, v in want.items()):
            return e
    return None


def main() -> None:
    common_at = {
        "設定": "設定1相当",
        "リセットの有無": "非リセット時",
        "短縮の有無": "上位後以外",
    }
    common_cz = {
        "設定": "設定1相当",
        "リセットの有無": "非リセット時",
        "短縮の有無": "上位後以外",
    }

    for slug, base in TOOLS.items():
        out = ROOT / "data" / "hyena" / "extracted" / slug
        out.mkdir(parents=True, exist_ok=True)
        text = urllib.request.urlopen(f"{base}/app.js", timeout=30).read().decode("utf-8")
        chunk = text.split("const data = [", 1)[1].split("];", 1)[0]
        import re

        entries: list[dict] = []
        for block in re.findall(r"\{[^{}]+\}", chunk):
            entries.append(json.loads(block))
        print(f"{slug}: {len(entries)} entries")
        (out / "entries.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")

        tk = "CZスルー回数"
        common = common_at if "at_tool" in slug else common_cz
        picks: list[tuple[str, dict]] = [("history_unknown", {**common, tk: "0", "前回AT終了時差枚数": "不問", "前回AT出玉": "不問", "前回AT当選ゾーン": "不問"})]
        picks.append(("reset_unknown", {**picks[0][1], "リセットの有無": "リセット時"}))
        for n in range(7):
            picks.append((f"through_{n}", {**common, tk: str(n), "前回AT終了時差枚数": "不問", "前回AT出玉": "不問", "前回AT当選ゾーン": "不問"}))
        picks.append(("diff_m4500_m4001", {**common, tk: "0", "前回AT終了時差枚数": "-4500~-4001", "前回AT出玉": "不問", "前回AT当選ゾーン": "不問"}))
        picks.append(("zone_901_1000", {**common, tk: "0", "前回AT終了時差枚数": "不問", "前回AT出玉": "不問", "前回AT当選ゾーン": "901~1000"}))

        for name, filt in picks:
            hit = pick_entries(entries, **filt)
            if not hit:
                print(f"  MISSING {name}")
                continue
            print(f"  fetch {name}")
            fetch_png(base, hit["src"], out / f"{name}.png")


if __name__ == "__main__":
    main()
