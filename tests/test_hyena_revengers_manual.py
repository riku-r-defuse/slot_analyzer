from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext
from slot_analyzer.hyena_manual import ManualInput, evaluate_manual
from slot_analyzer.hyena_manual_revengers import parse_revengers_manual


def _ctx(**kwargs) -> MachineContext:
    base = dict(
        cd_dai="0353",
        machine_name="スマスロ 東京リベンジャーズ",
        final_game=80,
        cd_kisyu="225080000",
    )
    base.update(kwargs)
    return MachineContext(**base)


def test_revengers_manual_cycle_at_150():
    ctx = _ctx(last_nmk_status="AT")
    manual = ManualInput(cycle_pt=155, cycle_exit="at")
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_cycle_at_150" in ids


def test_revengers_manual_cycle_at_green_10():
    ctx = _ctx(last_nmk_status="AT")
    manual = ManualInput(cycle_pt=12, cycle_exit="at", green_stage_change=True)
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_cycle_at_green_10" in ids


def test_revengers_manual_cycle_rb_90():
    ctx = _ctx(last_nmk_status="REG")
    manual = ManualInput(cycle_pt=95, cycle_exit="rb")
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_cycle_rb_90" in ids


def test_revengers_manual_reset_cycle_160pt():
    ctx = _ctx(is_reset=True, final_game=120)
    manual = ManualInput(cycle_pt=165, cycle_exit="reset")
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_reset_cycle_160pt" in ids


def test_revengers_manual_revenge_kakenuke():
    ctx = _ctx(final_game=20, last_nmk_status="AT")
    manual = ManualInput(revenge_context="kakenuke")
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_revenge_kakenuke" in ids


def test_revengers_manual_sub_itigo():
    ctx = _ctx()
    manual = ManualInput(sub_lcd="itigo_red")
    hits = evaluate_manual(ctx, manual, machine_key="tokyo_revengers")
    ids = {h.rule_id for h in hits}
    assert "revengers_manual_sub_itigo_kisaki" in ids


def test_parse_revengers_manual_aliases():
    parsed = parse_revengers_manual(
        cycle_pt=160,
        cycle_exit="at",
        green_stage="yes",
        revenge="駆け抜け",
        sub_lcd="一虎赤",
    )
    assert parsed["cycle_pt"] == 160
    assert parsed["cycle_exit"] == "at"
    assert parsed["green_stage_change"] is True
    assert parsed["revenge_context"] == "kakenuke"
    assert parsed["sub_lcd"] == "itigo_red"
