from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message


MACHINE = "shinuchi_yoshimune"
NAME = "スマスロ真打吉宗"

def test_yoshi_at_400_ready():
    ctx = MachineContext(cd_dai="0471", machine_name=NAME, final_game=410)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_hamari_400" in {h.rule_id for h in hits}


def test_yoshi_at_reset_100():
    ctx = MachineContext(
        cd_dai="0471", machine_name=NAME, final_game=120, is_reset=True
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_reset_100" in {h.rule_id for h in hits}


def test_yoshi_at_reset_250():
    ctx = MachineContext(
        cd_dai="0471", machine_name=NAME, final_game=260, is_reset=True
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    ids = {h.rule_id for h in hits}
    assert "yoshi_at_reset_250" in ids
    assert "yoshi_at_reset_100" in ids


def test_yoshi_at_through_6():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=75,
        reg_through_count=6,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_through_6" in {h.rule_id for h in hits}


def test_yoshi_cz_350_ready():
    ctx = MachineContext(cd_dai="0471", machine_name=NAME, final_game=360)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_cz_hamari_350" in {h.rule_id for h in hits}


def test_yoshi_cz_through_3():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=90,
        reg_through_count=3,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_cz_through_3" in {h.rule_id for h in hits}


def test_yoshi_deep_diff_at_1g():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=5,
        diff_coins=-5200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    ids = {h.rule_id for h in hits}
    assert "yoshi_at_diff_s_5001" in ids
    assert "yoshi_cz_diff_s_5001" in ids


def test_yoshi_diff_band_mid_minus():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=240,
        diff_coins=-2200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_diff_band_104" in {h.rule_id for h in hits}


def test_yoshi_upper_after_shallow_peak():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=15,
        prev_at_payout_proxy=2500,
        prev_at_zone_g_proxy=44,
        day_peak_diff_coins=800,
    )
    ids = {h.rule_id for h in evaluate_machine(ctx, machine_key=MACHINE)}
    assert "yoshi_at_upper_no_peak_10" in ids
    assert "yoshi_cz_upper_no_peak_10" in ids
    assert "yoshi_at_upper_peak_80" not in ids


def test_yoshi_upper_after_deep_peak():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=90,
        prev_at_payout_proxy=2100,
        prev_at_zone_g_proxy=42,
        day_peak_diff_coins=2500,
    )
    ids = {h.rule_id for h in evaluate_machine(ctx, machine_key=MACHINE)}
    assert "yoshi_at_upper_peak_80" in ids
    assert "yoshi_at_upper_no_peak_10" not in ids


def test_yoshi_prev_zone_at_10g():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=12,
        prev_at_zone_g_proxy=950,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_prev_zone_901_1000" in {h.rule_id for h in hits}


def test_yoshi_prev_zone_201_300():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=590,
        prev_at_zone_g_proxy=250,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_prev_zone_201_300" in {h.rule_id for h in hits}


def test_yoshi_prev_payout_2001_plus():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=760,
        prev_at_payout_proxy=2100,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_at_prev_payout_2001_plus" in {h.rule_id for h in hits}


def test_yoshi_prev_payout_cz_100g():
    ctx = MachineContext(
        cd_dai="0471",
        machine_name=NAME,
        final_game=110,
        prev_at_payout_proxy=2200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "yoshi_cz_prev_payout_2001" in {h.rule_id for h in hits}


def test_yoshi_message_shows_yame():
    ctx = MachineContext(cd_dai="0471", machine_name=NAME, final_game=410)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert "ヤメ:" in msg
    assert "AT後1G" in msg


def test_yoshi_below_threshold():
    ctx = MachineContext(cd_dai="0471", machine_name=NAME, final_game=200)
    ready = [
        h
        for h in evaluate_machine(ctx, machine_key=MACHINE)
        if h.status == "ready"
    ]
    assert ready == []
