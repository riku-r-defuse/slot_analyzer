from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_on_site_guides import format_on_site_guide, on_site_guide_title

MACHINE = "enen_fireforce2"
NAME = "Lパチスロ 炎炎ノ消防隊2"


def _ids(hits):
    return {h.rule_id for h in hits}


def test_enen2_bonus_600():
    ctx = MachineContext(cd_dai="0401", machine_name=NAME, final_game=620, cd_kisyu="225120000")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_bonus_600" in _ids(hits)
    hit = next(h for h in hits if h.rule_id == "enen2_bonus_600")
    assert "【D】" in hit.label


def test_enen2_shallow_no_hit():
    ctx = MachineContext(cd_dai="0401", machine_name=NAME, final_game=500, cd_kisyu="225120000")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_bonus_600" not in _ids(hits)


def test_enen2_reset_400():
    ctx = MachineContext(
        cd_dai="0401",
        machine_name=NAME,
        final_game=420,
        is_reset=True,
        cd_kisyu="225120000",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_reset_400" in _ids(hits)
    hit = next(h for h in hits if h.rule_id == "enen2_reset_400")
    assert "【B】" in hit.label
    assert hit.payout_pct == 105


def test_enen2_rb5():
    ctx = MachineContext(
        cd_dai="0401",
        machine_name=NAME,
        final_game=50,
        reg_through_count=5,
        cd_kisyu="225120000",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_rb5" in _ids(hits)
    assert "enen2_trap_5" not in _ids(hits)


def test_enen2_rb4():
    ctx = MachineContext(
        cd_dai="0401", machine_name=NAME, final_game=10, reg_through_count=4, cd_kisyu="225120000"
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_rb4" in _ids(hits)


def test_enen2_rb3_1200():
    ctx = MachineContext(
        cd_dai="0401",
        machine_name=NAME,
        final_game=1250,
        reg_through_count=3,
        cd_kisyu="225120000",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_rb3_1200" in _ids(hits)
    assert "enen2_rb2_1300" not in _ids(hits)


def test_enen2_rb2_1300():
    ctx = MachineContext(
        cd_dai="0401",
        machine_name=NAME,
        final_game=1350,
        reg_through_count=2,
        cd_kisyu="225120000",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_rb2_1300" in _ids(hits)


def test_enen2_at_1500():
    ctx = MachineContext(cd_dai="0401", machine_name=NAME, final_game=1550, cd_kisyu="225120000")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "enen2_at_1500" in _ids(hits)


def test_enen2_guide_and_footnote():
    ctx = MachineContext(cd_dai="0401", machine_name=NAME, final_game=650, cd_kisyu="225120000")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    guide = format_on_site_guide(hits[0], hits)
    assert on_site_guide_title(MACHINE) == "炎炎2現場早見"
    assert any("RB" in line or "スルー" in line for line in guide)
    msg = format_hyena_message("TEST", hits, business_date="2026-07-21")
    assert "早見" not in msg
    assert "RB" in msg or "600G" in msg
