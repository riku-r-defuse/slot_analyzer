from __future__ import annotations

from datetime import date

from slot_analyzer.derived_fields import (
    apply_hit_gate,
    classify_confidence,
    compute_derived,
    compute_score_filters,
    count_scoring_hits,
    dai_tail,
    days_since_first_data,
    has_meaningful_detail,
    weekday_from_date,
)


def test_weekday_from_date() -> None:
    assert weekday_from_date(date(2026, 7, 10)) == "金"


def test_dai_tail() -> None:
    assert dai_tail("0605") == 5


def test_classify_confidence() -> None:
    assert classify_confidence(None) == "none"
    assert classify_confidence(300) == "low"
    assert classify_confidence(1500) == "medium"
    assert classify_confidence(5000) == "high"


def test_compute_derived() -> None:
    derived = compute_derived(business_date="2026-07-10", cd_dai="0601", total_g=1500)
    assert derived["weekday"] == "金"
    assert derived["dai_tail"] == 1
    assert derived["confidence"] == "medium"
    assert derived["is_detail_complete"] == 1


def test_has_meaningful_detail() -> None:
    assert has_meaningful_detail(None) is False
    assert has_meaningful_detail(1000) is True


def test_days_since_first_data() -> None:
    assert days_since_first_data(business_date="2026-07-05", first_data_date="2026-07-07") is None
    assert days_since_first_data(business_date="2026-07-07", first_data_date="2026-07-07") == 1
    assert days_since_first_data(business_date="2026-07-11", first_data_date="2026-07-07") == 5
    assert days_since_first_data(business_date="2026-07-11", first_data_date=None) is None


def test_hit_gate_excludes_low_hits() -> None:
    assert apply_hit_gate("high", 4) == "low"
    assert apply_hit_gate("high", 6) == "medium"
    assert apply_hit_gate("medium", 6) == "low"
    assert apply_hit_gate("high", 10) == "high"


def test_count_scoring_hits() -> None:
    assert count_scoring_hits(machine_type="bb_rb", bb_count=10, reg_count=5) == 15
    assert count_scoring_hits(machine_type="at", bonus_count=12) == 12
    assert count_scoring_hits(machine_type="at", toku_count=8) == 8


def test_compute_derived_with_hit_gate() -> None:
    derived = compute_derived(
        business_date="2026-07-10",
        cd_dai="0601",
        total_g=4000,
        machine_type="bb_rb",
        bb_count=3,
        reg_count=1,
    )
    assert derived["confidence"] == "low"
    assert derived["confidence_reason"] == "low_hits"


def test_compute_strong_pick() -> None:
    from slot_analyzer.derived_fields import compute_strong_pick

    assert compute_strong_pick(score_diff_match=1, minrepo_machine_rating="◎", minrepo_tail_match=0) == 1
    assert compute_strong_pick(score_diff_match=1, minrepo_machine_rating=None, minrepo_tail_match=1) == 1
    assert compute_strong_pick(score_diff_match=0, minrepo_machine_rating="◎", minrepo_tail_match=1) == 0


def test_compute_score_filters() -> None:
    filters = compute_score_filters(setting_score=75.0, diff_coins=1200)
    assert filters == {
        "high_setting_score": 1,
        "positive_diff": 1,
        "score_diff_match": 1,
    }
    filters = compute_score_filters(setting_score=75.0, diff_coins=-500)
    assert filters["score_diff_match"] == 0
