from __future__ import annotations

from slot_analyzer.machine_type import (
    classify_machine_type,
    machine_type_label,
    setting_indicator_fields,
)


def test_classify_bb_rb_from_bb_count() -> None:
    assert classify_machine_type(bb_count=8) == "bb_rb"


def test_classify_bb_rb_from_bb_prob() -> None:
    assert classify_machine_type(bb_prob="1/317.4") == "bb_rb"


def test_reg_prob_does_not_force_bb_rb() -> None:
    assert classify_machine_type(toku_count=14, bonus_count=20) == "at"


def test_classify_at_from_toku_count() -> None:
    assert classify_machine_type(toku_count=14) == "at"


def test_classify_at_from_bonus_count() -> None:
    assert classify_machine_type(bonus_count=20) == "at"


def test_bb_rb_takes_priority_over_bonus_count() -> None:
    assert classify_machine_type(bb_count=3, bonus_count=20) == "bb_rb"


def test_classify_unknown() -> None:
    assert classify_machine_type() == "unknown"


def test_machine_type_label() -> None:
    assert machine_type_label("bb_rb") == "BB/RB"
    assert machine_type_label("at") == "AT"
    assert machine_type_label(None) == "不明"


def test_setting_indicator_fields() -> None:
    assert setting_indicator_fields("bb_rb") == ("bb_prob", "reg_prob", "combined_prob")
    assert setting_indicator_fields("at") == ("toku_ratio", "toku_count", "toku_max")
