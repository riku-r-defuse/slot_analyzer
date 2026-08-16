from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from slot_analyzer.parsers.ptown_detail_parser import parse_m06_detail

SAMPLE = Path(__file__).resolve().parents[1] / "_ptown_samples" / "m06_1083_body.json"


def test_parse_m06_detail() -> None:
    payload = json.loads(SAMPLE.read_text(encoding="utf-8"))
    records = parse_m06_detail(payload, shop_key="super_dome_shinhorikawa")
    assert len(records) == 7
    today = next(record for record in records if record.business_date == date(2026, 7, 10))
    assert today.cd_dai == "1083"
    assert today.total_g == 2539
    assert today.bb_count == 8
    assert today.reg_count == 12
    assert today.bonus_count == 20
    assert today.diff_coins == 281
    assert today.bb_prob == "1/317.4"
    assert today.reg_prob == "1/211.6"
    assert today.combined_prob == "1/127"
    assert today.final_game == 64
    assert today.max_payout == 656
    assert today.cd_dai_prev == "1082"
    assert today.cd_dai_next == "1085"
    assert today.fg_new == 0
    assert today.machine_type == "bb_rb"

    day_before = next(record for record in records if record.business_date == date(2026, 7, 9))
    assert day_before.diff_coins == 378
    assert day_before.bb_prob == "1/226.5"
