from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


MACHINE = "gundam_unicorn_kakusei_drive"
NAME = "Lパチスロ 機動戦士ガンダムユニコーン 覚醒DRIVE"


def test_uc2_at_550_ready():
    ctx = MachineContext(cd_dai="2001", machine_name=NAME, final_game=560)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "uc2_at_hamari_550" in {h.rule_id for h in hits}


def test_uc2_at_520_no_longer_ready():
    ctx = MachineContext(cd_dai="2001", machine_name=NAME, final_game=530)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    ids = {h.rule_id for h in hits}
    assert "uc2_at_hamari_520" not in ids
    assert "uc2_at_hamari_550" not in ids


def test_uc2_prev_payout_proxy():
    ctx = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=320,
        prev_at_payout_proxy=1200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "uc2_at_prev_payout_1001_1400" in {h.rule_id for h in hits}


def test_uc2_diff_band_104():
    ctx = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=350,
        diff_coins=-3200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "uc2_at_diff_band_104" in {h.rule_id for h in hits}


def test_uc2_diff_band_below_g():
    ctx = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=300,
        diff_coins=-3200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "uc2_at_diff_band_104" not in {h.rule_id for h in hits}


def test_uc2_cz_through_4_needs_g():
    shallow = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=50,
        reg_through_count=4,
    )
    deep = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=420,
        reg_through_count=4,
    )
    assert "uc2_cz_through_4" not in {
        h.rule_id for h in evaluate_machine(shallow, machine_key=MACHINE)
    }
    assert "uc2_cz_through_4" in {
        h.rule_id for h in evaluate_machine(deep, machine_key=MACHINE)
    }


def test_uc2_cz_through_6_any_g():
    ctx = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=20,
        reg_through_count=6,
    )
    ids = {h.rule_id for h in evaluate_machine(ctx, machine_key=MACHINE)}
    assert "uc2_cz_through_6" in ids


def test_uc2_upper_hint_needs_1400():
    low = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=20,
        prev_at_payout_proxy=1200,
    )
    high = MachineContext(
        cd_dai="2001",
        machine_name=NAME,
        final_game=20,
        prev_at_payout_proxy=1500,
    )
    assert "uc2_upper_at_hint_shallow" not in {
        h.rule_id for h in evaluate_machine(low, machine_key=MACHINE)
    }
    assert "uc2_upper_at_hint_shallow" in {
        h.rule_id for h in evaluate_machine(high, machine_key=MACHINE)
    }


def test_uc2_below_threshold():
    ctx = MachineContext(cd_dai="2001", machine_name=NAME, final_game=200)
    ready = [
        h
        for h in evaluate_machine(ctx, machine_key=MACHINE)
        if h.status == "ready"
    ]
    assert ready == []
