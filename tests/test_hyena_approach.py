from __future__ import annotations

from slot_analyzer.hyena_eval import (
    MachineContext,
    evaluate_approaches,
    evaluate_high_ev_approaches,
    evaluate_machine,
)
from slot_analyzer.hyena_payout_display import is_high_ev_hit

MACHINE = "hokuto_tenseisyo2"
NAME = "スマスロ北斗の拳 転生の章2"


def test_approach_before_yugu_band() -> None:
    """ゆぐ帯(400-550)の手前は接近、帯内は通常ヒット."""
    approach_ctx = MachineContext(
        cd_dai="89",
        machine_name=NAME,
        final_game=320,
        diff_coins=-1000,
    )
    approaches = evaluate_approaches(approach_ctx, machine_key=MACHINE, window_g=100)
    assert any(h.rule_id == "hokuto_final_g_yugu" for h in approaches)

    high = evaluate_high_ev_approaches(
        approach_ctx, machine_key=MACHINE, base_window=100, wide_window=180
    )
    assert any(h.rule_id == "hokuto_final_g_yugu" for h in high)

    hit_ctx = MachineContext(
        cd_dai="89",
        machine_name=NAME,
        final_game=520,
        diff_coins=-1000,
    )
    hits = evaluate_machine(hit_ctx, machine_key=MACHINE)
    yugu = next(h for h in hits if h.rule_id == "hokuto_final_g_yugu")
    assert is_high_ev_hit(yugu, min_payout=110.0)
    approach_ids = {
        h.rule_id
        for h in evaluate_approaches(hit_ctx, machine_key=MACHINE, window_g=100)
    }
    assert "hokuto_final_g_yugu" not in approach_ids
