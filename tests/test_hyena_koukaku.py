from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message


MACHINE = "koukaku_shell"
NAME = "スマスロ 攻殻機動隊"


def test_koukaku_cz_through_4():
    ctx = MachineContext(
        cd_dai="0528",
        machine_name=NAME,
        final_game=10,
        reg_through_count=4,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "koukaku_cz_through_4" in {h.rule_id for h in hits}


def test_koukaku_cz_through_3():
    ctx = MachineContext(
        cd_dai="0528",
        machine_name=NAME,
        final_game=240,
        reg_through_count=3,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "koukaku_cz_through_3" in {h.rule_id for h in hits}


def test_koukaku_cz_through_2_diff_band():
    ctx = MachineContext(
        cd_dai="0528",
        machine_name=NAME,
        final_game=250,
        reg_through_count=2,
        diff_coins=600,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "koukaku_cz_through_2" in {h.rule_id for h in hits}


def test_koukaku_mode_a_through_1():
    ctx = MachineContext(
        cd_dai="0528",
        machine_name=NAME,
        final_game=410,
        reg_through_count=1,
        diff_coins=-200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "koukaku_cz_mode_a_through_1" in {h.rule_id for h in hits}


def test_koukaku_hamari_550():
    ctx = MachineContext(cd_dai="0528", machine_name=NAME, final_game=560)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "koukaku_cz_hamari_550" in {h.rule_id for h in hits}


def test_koukaku_visual_shallow():
    ctx = MachineContext(cd_dai="0528", machine_name=NAME, final_game=50)
    visual = [
        h
        for h in evaluate_machine(ctx, machine_key=MACHINE)
        if h.status == "visual"
    ]
    assert any(h.rule_id == "koukaku_mode_hint_shallow" for h in visual)


def test_koukaku_message_priority():
    ctx = MachineContext(
        cd_dai="0528",
        machine_name=NAME,
        final_game=5,
        reg_through_count=4,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert "攻殻" in msg
    assert "• S " in msg or "[S]" in msg or "機械割110%" in msg

