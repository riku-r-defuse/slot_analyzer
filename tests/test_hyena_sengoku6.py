from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_sengoku6_at_after_610():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="L戦国コレクション6",
        final_game=650,
        cd_kisyu="99120376",
    )
    hits = evaluate_machine(ctx, machine_key="sengoku_collection6")
    ids = {h.rule_id for h in hits}
    assert "sengoku6_at_after_610" in ids


def test_sengoku6_reset_180():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="L戦国コレクション6",
        final_game=200,
        is_reset=True,
        cd_kisyu="99120376",
    )
    hits = evaluate_machine(ctx, machine_key="sengoku_collection6")
    ids = {h.rule_id for h in hits}
    assert "sengoku6_reset_180" in ids


def test_sengoku6_2000mode_4cond_hits():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="L戦国コレクション6",
        final_game=40,
        cd_kisyu="99120376",
        diff_coins=-800,
        day_trough_diff_coins=-2500,
        prev_at_zone_g_proxy=80,
        prev_prev_at_zone_g_proxy=120,
        prev_prev_prev_at_zone_g_proxy=50,
    )
    hits = evaluate_machine(ctx, machine_key="sengoku_collection6")
    ids = {h.rule_id for h in hits}
    assert "sengoku6_2000mode_4cond" in ids
    assert "sengoku6_2000mode_3cond" in ids


def test_sengoku6_2000mode_miss_when_recovered_2000():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="L戦国コレクション6",
        final_game=40,
        cd_kisyu="99120376",
        diff_coins=-400,
        day_trough_diff_coins=-2500,
        prev_at_zone_g_proxy=80,
        prev_prev_at_zone_g_proxy=120,
        prev_prev_prev_at_zone_g_proxy=50,
    )
    hits = evaluate_machine(ctx, machine_key="sengoku_collection6")
    ids = {h.rule_id for h in hits}
    assert "sengoku6_2000mode_4cond" not in ids
    assert "sengoku6_2000mode_3cond" not in ids


def test_sengoku6_2000mode_3cond_without_third_at():
    ctx = MachineContext(
        cd_dai="100",
        machine_name="L戦国コレクション6",
        final_game=40,
        cd_kisyu="99120376",
        diff_coins=-2000,
        day_trough_diff_coins=-2500,
        prev_at_zone_g_proxy=90,
        prev_prev_at_zone_g_proxy=40,
    )
    hits = evaluate_machine(ctx, machine_key="sengoku_collection6")
    ids = {h.rule_id for h in hits}
    assert "sengoku6_2000mode_3cond" in ids
    assert "sengoku6_2000mode_4cond" not in ids
