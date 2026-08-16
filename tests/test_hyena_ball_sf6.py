from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_bigdream_ball_from_last_at_550():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="ビッグドリーム",
        final_game=1800,
        cd_kisyu="99120367",
        prev_at_payout_proxy=800,
    )
    hits = evaluate_machine(ctx, machine_key="bigdream")
    ids = {h.rule_id for h in hits}
    assert "bigdream_ball_1501_2000" in ids
    assert "bigdream_ball_2001_3000" not in ids


def test_bigdream_ball_spans_prev_zone():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="ビッグドリーム",
        final_game=700,
        cd_kisyu="99120367",
        prev_at_payout_proxy=200,
        prev_at_zone_g_proxy=900,
        prev_prev_at_payout_proxy=700,
    )
    hits = evaluate_machine(ctx, machine_key="bigdream")
    ids = {h.rule_id for h in hits}
    assert "bigdream_ball_1501_2000" in ids


def test_bigdream_ball_miss_without_550_ancestor():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="ビッグドリーム",
        final_game=1800,
        cd_kisyu="99120367",
        prev_at_payout_proxy=200,
        prev_at_zone_g_proxy=400,
        prev_prev_at_payout_proxy=100,
        prev_prev_at_zone_g_proxy=500,
        prev_prev_prev_at_payout_proxy=80,
    )
    hits = evaluate_machine(ctx, machine_key="bigdream")
    ids = {h.rule_id for h in hits}
    assert "bigdream_ball_1501_2000" not in ids
    assert "bigdream_ball_2001_3000" not in ids


def test_bigdream_ball_2001_band_and_over_3000():
    mid = MachineContext(
        cd_dai="100",
        machine_name="ビッグドリーム",
        final_game=2500,
        cd_kisyu="99120367",
        prev_at_payout_proxy=600,
    )
    over = MachineContext(
        cd_dai="101",
        machine_name="ビッグドリーム",
        final_game=3200,
        cd_kisyu="99120367",
        prev_at_payout_proxy=600,
    )
    mid_ids = {h.rule_id for h in evaluate_machine(mid, machine_key="bigdream")}
    over_ids = {h.rule_id for h in evaluate_machine(over, machine_key="bigdream")}
    assert "bigdream_ball_2001_3000" in mid_ids
    assert "bigdream_ball_1501_2000" not in mid_ids
    assert "bigdream_ball_2001_3000" not in over_ids
    assert "bigdream_ball_1501_2000" not in over_ids


def test_sf6_upper_fb0_at_and_fb():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="ストリートファイター6",
        final_game=130,
        cd_kisyu="99120385",
        reg_through_count=0,
        prev_at_zone_g_proxy=2,
        day_peak_diff_coins=2100,
    )
    ids = {h.rule_id for h in evaluate_machine(ctx, machine_key="street_fighter6")}
    assert "sf6_at_upper_fb0_60" in ids
    assert "sf6_fb_upper_fb0_120" in ids


def test_sf6_upper_misses_without_peak_or_shallow_rb():
    no_peak = MachineContext(
        cd_dai="100",
        machine_name="ストリートファイター6",
        final_game=130,
        cd_kisyu="99120385",
        reg_through_count=0,
        prev_at_zone_g_proxy=2,
        day_peak_diff_coins=1500,
        diff_coins=1500,
    )
    deep_rb = MachineContext(
        cd_dai="101",
        machine_name="ストリートファイター6",
        final_game=130,
        cd_kisyu="99120385",
        reg_through_count=0,
        prev_at_zone_g_proxy=50,
        day_peak_diff_coins=2100,
    )
    no_peak_ids = {h.rule_id for h in evaluate_machine(no_peak, machine_key="street_fighter6")}
    deep_ids = {h.rule_id for h in evaluate_machine(deep_rb, machine_key="street_fighter6")}
    assert "sf6_at_upper_fb0_60" not in no_peak_ids
    assert "sf6_fb_upper_fb0_120" not in no_peak_ids
    assert "sf6_at_upper_fb0_60" not in deep_ids
    assert "sf6_fb_upper_fb0_120" not in deep_ids
