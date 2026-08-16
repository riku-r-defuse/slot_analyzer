from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext
from slot_analyzer.hyena_manual import ManualInput, evaluate_manual


def _god_ctx(**kwargs) -> MachineContext:
    base = dict(
        cd_dai="685",
        machine_name="繝溘Μ繧ｪ繝ｳ繧ｴ繝・ラ",
        final_game=68,
        prev_at_payout_proxy=1143,
        prev_at_zone_g_proxy=1403,
    )
    base.update(kwargs)
    return MachineContext(**base)


def test_zeus_v_1101_no_1g_manual_hit() -> None:
    ctx = _god_ctx()
    manual = ManualInput(
        prev_menu_symbol_v=True,
        chain_1g_announce=False,
    )
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    ids = {h.rule_id for h in hits}
    assert "zeus_v_1101_no_1g_announce" in ids


def test_zeus_v_1101_with_1g_manual_hit() -> None:
    ctx = _god_ctx()
    manual = ManualInput(
        prev_menu_symbol_v=True,
        chain_1g_announce=True,
    )
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "zeus_v_1101_with_1g_announce" in {h.rule_id for h in hits}


def test_zeus_v_manual_miss_when_not_v() -> None:
    ctx = _god_ctx()
    manual = ManualInput(prev_menu_symbol_v=False, chain_1g_announce=False)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "zeus_v_1101_no_1g_announce" not in {h.rule_id for h in hits}


def test_god_prev_aka7_manual_hit() -> None:
    ctx = _god_ctx(final_game=10)
    manual = ManualInput(prev_at_trigger_aka7=True)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "god_prev_aka7" in {h.rule_id for h in hits}


def test_not_aka7_zone_band_manual_hit() -> None:
    ctx = _god_ctx(
        final_game=500,
        prev_at_zone_g_proxy=1450,
    )
    manual = ManualInput(prev_at_trigger_aka7=False)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "god_not_aka7_zone_bands" in {h.rule_id for h in hits}


def test_gaea_bell2_manual_hit() -> None:
    ctx = _god_ctx(final_game=100)
    manual = ManualInput(after_gaea_stage_exit=True, gaea_bell_count=2)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "gaea_110_over" in {h.rule_id for h in hits}


def test_gaea_bell1_v_manual_hit() -> None:
    ctx = _god_ctx(final_game=100)
    manual = ManualInput(
        after_gaea_stage_exit=True,
        gaea_bell_count=1,
        gaea_prev_symbol="V",
    )
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "gaea_106_over" in {h.rule_id for h in hits}


def test_history_combo_manual_hit() -> None:
    ctx = _god_ctx(
        final_game=250,
        prev_at_payout_proxy=1500,
        prev_at_zone_g_proxy=1200,
    )
    manual = ManualInput(prev_prev_category="reigu_a", prev_at_trigger_aka7=False)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "hist_yugu_b_x_reigu_a" in {h.rule_id for h in hits}


def test_history_combo_matrix_full_36_yugu_d_x_yugu_a() -> None:
    ctx = _god_ctx(
        final_game=45,
        prev_at_payout_proxy=800,
        prev_at_zone_g_proxy=1500,
    )
    manual = ManualInput(prev_prev_category="yugu_a", prev_at_trigger_aka7=False)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "hist_yugu_d_x_yugu_a" in {h.rule_id for h in hits}


def test_history_combo_skips_aka7() -> None:
    ctx = _god_ctx(
        final_game=250,
        prev_at_payout_proxy=1500,
        prev_at_zone_g_proxy=1200,
    )
    manual = ManualInput(prev_prev_category="reigu_a", prev_at_trigger_aka7=True)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "hist_yugu_b_x_reigu_a" not in {h.rule_id for h in hits}


def test_loop_first_hit_within_manual_hit() -> None:
    ctx = _god_ctx(final_game=50, prev_at_zone_g_proxy=400)
    manual = ManualInput(first_hit_within_37=True, games_since_first_hit=20)
    hits = evaluate_manual(ctx, manual, machine_key="million_god_kiseki")
    assert "loop_zone_37_509_first_36" in {h.rule_id for h in hits}
