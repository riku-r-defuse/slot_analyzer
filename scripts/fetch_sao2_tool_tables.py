#!/usr/bin/env python3
"""Download SAO2 Wasaru CZ/AT ceiling tool table PNGs."""
from __future__ import annotations

import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_CZ = ROOT / "data" / "hyena" / "extracted" / "sao2_cz_tool"
OUT_AT = ROOT / "data" / "hyena" / "extracted" / "sao2_at_tool"

CZ_BASE = "https://wosaru.github.io/SAO2_CZ_JgM3Wcrt6pP7hZBn_20260716/images"
AT_BASE = "https://wosaru.github.io/SAO2_AT_PtWZ2H2MGEp9ciZe_20260716/images"

CZ_FILES = {
    "non_upper_0": "10001_設定1想定_非リセット時_上位後以外_0.png",
    "non_upper_1": "10002_設定1想定_非リセット時_上位後以外_1.png",
    "non_upper_2": "10003_設定1想定_非リセット時_上位後以外_2.png",
    "non_upper_3": "10004_設定1想定_非リセット時_上位後以外_3※参考値.png",
    "non_upper_any": "10005_設定1想定_非リセット時_上位後以外_不問.png",
    "upper_no_zekken_0": "10006_設定1想定_非リセット時_上位後(絶剣を含まない)_0.png",
    "upper_zekken_0": "10007_設定1想定_非リセット時_上位後(絶剣を含む)※参考値_0.png",
    "reset_non_upper_0": "10008_設定1想定_リセット時_上位後以外_0.png",
    "reset_non_upper_1": "10009_設定1想定_リセット時_上位後以外_1.png",
    "reset_non_upper_any": "10010_設定1想定_リセット時_上位後以外_不問.png",
}

AT_FILES = {
    "non_upper_0": "10001_設定1想定_非リセット時_上位後以外_0.png",
    "non_upper_1": "10002_設定1想定_非リセット時_上位後以外_1.png",
    "non_upper_2": "10003_設定1想定_非リセット時_上位後以外_2.png",
    "non_upper_3": "10004_設定1想定_非リセット時_上位後以外_3.png",
    "non_upper_any": "10005_設定1想定_非リセット時_上位後以外_不問.png",
    "upper_no_zekken_0": "10006_設定1想定_非リセット時_上位後(絶剣を含まない)_0.png",
    "upper_no_zekken_1": "10007_設定1想定_非リセット時_上位後(絶剣を含まない)_1.png",
    "upper_no_zekken_any": "10008_設定1想定_非リセット時_上位後(絶剣を含まない)_不問.png",
    "upper_zekken_0": "10009_設定1想定_非リセット時_上位後(絶剣を含む)※参考値_0.png",
    "upper_zekken_any": "10011_設定1想定_非リセット時_上位後(絶剣を含む)※参考値_不問.png",
    "reset_non_upper_0": "10012_設定1想定_リセット時_上位後以外_0.png",
    "reset_non_upper_1": "10013_設定1想定_リセット時_上位後以外_1.png",
    "reset_non_upper_any": "10014_設定1想定_リセット時_上位後以外_不問.png",
}


def fetch_all(base: str, out: Path, files: dict[str, str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for key, name in files.items():
        url = f"{base}/{urllib.parse.quote(name)}"
        dest = out / f"{key}.png"
        print(f"fetch {key} -> {dest.name}")
        urllib.request.urlretrieve(url, dest)
        print(f"  ok {dest.stat().st_size} bytes")


def main() -> None:
    fetch_all(CZ_BASE, OUT_CZ, CZ_FILES)
    fetch_all(AT_BASE, OUT_AT, AT_FILES)


if __name__ == "__main__":
    main()
