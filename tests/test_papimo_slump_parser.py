from __future__ import annotations

from pathlib import Path

from PIL import Image

from slot_analyzer.parsers.papimo_slump_parser import parse_slump_png_diff
from slot_analyzer.parsers.ptown_parser import estimate_toku_ratio

PROBE_DIR = Path(__file__).resolve().parents[1] / "_probe_detail"


def test_parse_slump_png_diff_sample() -> None:
    image = Image.open(PROBE_DIR / "papimo_slp_1041.png")
    diff = parse_slump_png_diff(image)
    assert diff is not None
    assert -1800 <= diff <= -1000


def test_estimate_toku_ratio() -> None:
    ratio = estimate_toku_ratio(toku_count=6, toku_max=156, total_g=900)
    assert ratio == 104.0
