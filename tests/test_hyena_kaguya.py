from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.parsers.ptown_hist import extract_kaguya_hist


MACHINE = "kaguya_love_war"
NAME = "Lパチスロ かぐや様は告らせたい"


def test_kaguya_hist_split_reg_cz():
    hist = [
        {"bonusId": 3, "nmk_status": "CZ", "fg_end": True},
        {"bonusId": 2, "nmk_status": "CZ", "fg_end": True},
        {"bonusId": 1, "nmk_status": "REG", "fg_end": True},
    ]
    proxy = extract_kaguya_hist(hist)
    assert proxy.applicable
    assert proxy.reg_through == 1
    assert proxy.cz_through == 2
    assert proxy.total_through == 3


def test_kaguya_cz_nr_r0_cz3p():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name=NAME,
        is_reset=False,
        kaguya_reg_through=0,
        kaguya_cz_through=3,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kaguya_cz_nr_r0_cz3p" in {h.rule_id for h in hits}


def test_kaguya_cz_rs_r2_any():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name=NAME,
        is_reset=True,
        kaguya_reg_through=2,
        kaguya_cz_through=1,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kaguya_cz_rs_r2_any" in {h.rule_id for h in hits}


def test_kaguya_zone130_t2_morning():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name=NAME,
        final_game=130,
        is_reset=False,
        kaguya_total_through=2,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kaguya_z130_t2_c5_nr_morning" in {h.rule_id for h in hits}


def test_kaguya_lcd_border_near():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name=NAME,
        final_game=120,
    )
    visual = [
        h
        for h in evaluate_machine(ctx, machine_key=MACHINE)
        if h.rule_id == "kaguya_lcd_border_hint"
    ]
    assert visual
    assert visual[0].status == "visual"


def test_kaguya_message_format():
    ctx = MachineContext(
        cd_dai="0496",
        machine_name=NAME,
        final_game=120,
        is_reset=False,
        kaguya_reg_through=0,
        kaguya_cz_through=3,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert "見て" in msg
    assert "かぐや" in msg
    assert "あれば~" in msg or "機械割" in msg

