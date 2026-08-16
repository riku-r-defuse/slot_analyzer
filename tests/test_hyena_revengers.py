from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_revengers_at_01through_510():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=520,
        reg_through_count=0,
        cd_kisyu="225080000",
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_at_01through_510" in ids
    assert "revengers_at_3through_350" not in ids


def test_revengers_at_3through_350():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=360,
        reg_through_count=3,
        last_nmk_status="REG",
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits if h.status == "ready"}
    assert "revengers_at_3through_350" in ids


def test_revengers_at_4through_any():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=10,
        reg_through_count=4,
        last_nmk_status="REG",
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits if h.status == "ready"}
    assert "revengers_at_4through" in ids


def test_revengers_reset_at_70():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=100,
        is_reset=True,
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits if h.status == "ready"}
    assert "revengers_reset_at_70" in ids


def test_revengers_reset_rb1_220():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=250,
        is_reset=True,
        reg_through_count=1,
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits if h.status == "ready"}
    assert "revengers_reset_rb1_220" in ids


def test_revengers_visual_revenge_pullback():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=30,
        last_nmk_status="at",
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    visual_ids = {h.rule_id for h in hits if h.status == "visual"}
    assert "revengers_visual_revenge_pullback" in visual_ids
    hit = next(h for h in hits if h.rule_id == "revengers_visual_revenge_pullback")
    assert len(hit.manual_check) >= 3
    assert hit.manual_check[0].startswith("①")


def test_revengers_below_threshold():
    ctx = MachineContext(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=400,
        reg_through_count=1,
    )
    hits = evaluate_machine(ctx, machine_key="tokyo_revengers")
    ready = [h for h in hits if h.status == "ready"]
    assert ready == []
