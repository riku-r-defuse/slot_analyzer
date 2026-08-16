from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine


def test_karakuri_cz_590():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=600,
        cd_kisyu="99120372",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz_ceiling_590" in ids
    assert "karakuri_at_ceiling_1140" not in ids


def test_karakuri_at_1140():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=1200,
        cd_kisyu="226060000",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_at_ceiling_1140" in ids
    assert "karakuri_cz_ceiling_590" not in ids


def test_karakuri_at_500_tool_band():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=500,
        cd_kisyu="99120372",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_at_500" in ids
    assert "karakuri_at_550" not in ids
    assert "karakuri_cz_ceiling_590" not in ids


def test_karakuri_cz0_500():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=500,
        reg_through_count=0,
        last_nmk_status="REG",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz0_500" in ids
    assert "karakuri_cz0_600" not in ids


def test_karakuri_cz0_below_500():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=450,
        reg_through_count=0,
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz0_500" not in ids


def test_karakuri_cz1_500():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=500,
        reg_through_count=1,
        last_nmk_status="REG",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz1_500" in ids
    assert "karakuri_cz0_500" not in ids


def test_karakuri_cz2_550():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=550,
        reg_through_count=2,
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz2_550" in ids


def test_karakuri_cz3_600():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=600,
        reg_through_count=3,
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz3_600" in ids


def test_karakuri_below_threshold():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=350,
        reg_through_count=1,
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ready = [h for h in hits if h.status == "ready"]
    assert ready == []


def test_karakuri_4_through():
    ctx = MachineContext(
        cd_dai="1215",
        machine_name="Lパチスロ からくりサーカス2",
        final_game=50,
        reg_through_count=4,
        last_nmk_status="REG",
    )
    hits = evaluate_machine(ctx, machine_key="karakuri_circus2")
    ids = {h.rule_id for h in hits}
    assert "karakuri_cz_4_through" in ids
