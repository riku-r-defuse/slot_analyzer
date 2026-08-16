from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine

MACHINE = "kabaneri_kaimon"
NAME = "スマスロ 甲鉄城のカバネリ 海門決戦"


def test_kabaneri_st_3through_250():
    ctx = MachineContext(
        cd_dai="3301",
        machine_name=NAME,
        final_game=260,
        reg_through_count=3,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_st_3through_250" in {h.rule_id for h in hits}


def test_kabaneri_kageyuki_1500():
    ctx = MachineContext(
        cd_dai="3302",
        machine_name=NAME,
        final_game=30,
        final_upper_payout_proxy=1700,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_kageyuki_1500_1999" in {h.rule_id for h in hits}


def test_kabaneri_kageyuki_ignores_full_chain_payout():
    ctx = MachineContext(
        cd_dai="3302b",
        machine_name=NAME,
        final_game=30,
        prev_at_payout_proxy=1700,
        final_upper_payout_proxy=400,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_kageyuki_1500_1999" not in {h.rule_id for h in hits}


def test_kabaneri_st_diff_pla_10g():
    ctx = MachineContext(
        cd_dai="3303",
        machine_name=NAME,
        final_game=15,
        diff_coins=1200,
        reg_through_count=0,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_st_diff_0through_104" in {h.rule_id for h in hits}


def test_kabaneri_zone300_sweet_diff():
    ctx = MachineContext(
        cd_dai="3304",
        machine_name=NAME,
        final_game=145,
        diff_coins=-4800,
        reg_through_count=0,
        cycle_2_reached_proxy=False,
        is_shortened_proxy=False,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_zone300_0through_104" in {h.rule_id for h in hits}


def test_kabaneri_zone300_rejects_cycle2():
    ctx = MachineContext(
        cd_dai="3304b",
        machine_name=NAME,
        final_game=145,
        diff_coins=-4800,
        reg_through_count=0,
        cycle_2_reached_proxy=True,
        is_shortened_proxy=False,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_zone300_0through_104" not in {h.rule_id for h in hits}


def test_kabaneri_kakenuke_pla_0g():
    ctx = MachineContext(
        cd_dai="3305",
        machine_name=NAME,
        final_game=5,
        diff_coins=1100,
        prev_at_payout_proxy=-200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_st_kakenuke_pla_104" in {h.rule_id for h in hits}


def test_kabaneri_reset_excluded():
    ctx = MachineContext(cd_dai="3306", machine_name=NAME, final_game=100)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert not any(h.rule_id.startswith("kabaneri_reset") for h in hits)
