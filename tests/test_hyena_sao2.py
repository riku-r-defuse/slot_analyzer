from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_sao2_at0_350():
    ctx = MachineContext(
        cd_dai="536",
        machine_name="Lソードアート・オンラインII",
        final_game=350,
        reg_through_count=0,
        cd_kisyu="226050001",
    )
    hits = evaluate_machine(ctx, machine_key="sao2_online2")
    ids = {h.rule_id for h in hits}
    assert "sao2_at0_350" in ids
    assert "sao2_at1_700" not in ids


def test_sao2_at1_700():
    ctx = MachineContext(
        cd_dai="536",
        machine_name="Lソードアート・オンラインII",
        final_game=700,
        reg_through_count=1,
        cd_kisyu="226050001",
    )
    hits = evaluate_machine(ctx, machine_key="sao2_online2")
    ids = {h.rule_id for h in hits}
    assert "sao2_at1_700" in ids
    assert "sao2_at0_350" not in ids


def test_sao2_cz1_348():
    ctx = MachineContext(
        cd_dai="536",
        machine_name="Lソードアート・オンラインII",
        final_game=348,
        reg_through_count=1,
        cd_kisyu="226050001",
    )
    hits = evaluate_machine(ctx, machine_key="sao2_online2")
    ids = {h.rule_id for h in hits}
    assert "sao2_cz1_348" in ids
    assert "sao2_cz1_313" in ids


def test_sao2_cz_reset():
    ctx = MachineContext(
        cd_dai="536",
        machine_name="Lソードアート・オンラインII",
        final_game=50,
        is_reset=True,
        reg_through_count=0,
        cd_kisyu="226050001",
    )
    hits = evaluate_machine(ctx, machine_key="sao2_online2")
    ids = {h.rule_id for h in hits}
    assert "sao2_cz_reset_0_through" in ids


def test_sao2_at_without_through_no_at_rule():
    ctx = MachineContext(
        cd_dai="536",
        machine_name="Lソードアート・オンラインII",
        final_game=400,
        cd_kisyu="226050001",
    )
    hits = evaluate_machine(ctx, machine_key="sao2_online2")
    ids = {h.rule_id for h in hits}
    assert "sao2_at0_400" not in ids
