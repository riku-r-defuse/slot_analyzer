from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from slot_analyzer.parsers.ptown_parser import (
    estimate_total_g,
    parse_machine_daily,
    parse_machine_index,
    parse_ymd_biz,
)

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "_ptown_samples"


def test_parse_ymd_biz() -> None:
    assert parse_ymd_biz(20260710) == date(2026, 7, 10)


def test_parse_machine_index() -> None:
    payload = json.loads((SAMPLE_DIR / "m03-002.json").read_text(encoding="utf-8"))
    models = parse_machine_index(payload)
    assert len(models) == 76
    hokuto = next(model for model in models if "北斗" in model.machine_name)
    assert hokuto.cd_kisyu == "99120343"
    assert len(hokuto.table_numbers) == 20
    assert hokuto.table_numbers[0] == "0686"


def test_parse_machine_daily() -> None:
    payload = json.loads((SAMPLE_DIR / "m05-003_0.json").read_text(encoding="utf-8"))
    records = parse_machine_daily(
        payload,
        shop_key="super_dome_shinhorikawa",
        machine_name="L北斗 転生の章2",
        bai=21.7,
        day_offsets=(0, 1),
    )
    assert len(records) == 40
    first = records[0]
    assert first.cd_dai == "0686"
    assert first.toku_count == 6
    assert first.toku_ratio == 101.0
    assert first.toku_max == 156
    assert first.estimated_total_g == estimate_total_g(6, 101.0, 156)
    assert first.machine_type == "at"


def test_estimate_total_g() -> None:
    assert estimate_total_g(6, 101.0, 156) == 927
    assert estimate_total_g(0, 0, 156) is None
