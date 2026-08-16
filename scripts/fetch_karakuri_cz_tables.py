#!/usr/bin/env python3
"""Download Karakuri2 CZ tool table PNGs (設定混合・非リセット・上位後以外・不問×3)."""
from __future__ import annotations

import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://wosaru.github.io/karakuri2_CZ_CacgPKuXwrV4wNGx_20260812/images"
OUT = Path(__file__).resolve().parents[1] / "data" / "hyena" / "extracted" / "karakuri_cz_tool"

FILES = {
    0: "10006_設定混合_非リセット時_上位後以外_0_不問_不問_不問.png",
    1: "10007_設定混合_非リセット時_上位後以外_1_不問_不問_不問.png",
    2: "10008_設定混合_非リセット時_上位後以外_2_不問_不問_不問.png",
    3: "10009_設定混合_非リセット時_上位後以外_3_不問_不問_不問.png",
    4: "10010_設定混合_非リセット時_上位後以外_4_不問_不問_不問.png",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for thru, name in FILES.items():
        url = f"{BASE}/{urllib.parse.quote(name)}"
        dest = OUT / f"cz{thru}_mixed.png"
        print(f"fetch cz{thru} -> {dest.name}")
        urllib.request.urlretrieve(url, dest)
        print(f"  ok {dest.stat().st_size} bytes")


if __name__ == "__main__":
    main()
