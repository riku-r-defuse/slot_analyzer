from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.hyena_on_site_guides import format_on_site_guide, on_site_guide_title

MACHINE = "monkey_turn_v"
NAME = "スマスロモンキーターンⅤ"


def _ids(hits):
    return {h.rule_id for h in hits}


def test_monkey_ceiling_380_only_auto():
    ctx = MachineContext(cd_dai="0484", machine_name=NAME, final_game=400, cd_kisyu="223100009")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert _ids(hits) == {"monkey_ceiling_380"}
    hit = hits[0]
    assert "【A】" in hit.label
    assert hit.payout_pct == 104
    assert hit.status != "visual"


def test_monkey_ceiling_440_deep():
    ctx = MachineContext(cd_dai="0484", machine_name=NAME, final_game=450, cd_kisyu="223100009")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "monkey_ceiling_380" in _ids(hits)
    assert "monkey_ceiling_440" in _ids(hits)


def test_monkey_ceiling_shallow_no_notify():
    ctx = MachineContext(cd_dai="0484", machine_name=NAME, final_game=300, cd_kisyu="223100009")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits == []


def test_monkey_reset_not_auto():
    ctx = MachineContext(
        cd_dai="0484",
        machine_name=NAME,
        final_game=40,
        is_reset=True,
        cd_kisyu="223100009",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "monkey_reset_0" not in _ids(hits)
    assert hits == []


def test_monkey_midgame_no_visual_spam():
    ctx = MachineContext(cd_dai="0484", machine_name=NAME, final_game=100, cd_kisyu="223100009")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits == []


def test_monkey_aoshima_band_no_notify():
    ctx = MachineContext(cd_dai="0484", machine_name=NAME, final_game=55, cd_kisyu="223100009")
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits == []


def test_monkey_on_site_guide_and_footnote():
    ctx = MachineContext(
        cd_dai="0484",
        machine_name=NAME,
        final_game=400,
        cd_kisyu="223100009",
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert hits
    guide = format_on_site_guide(hits[0], hits)
    assert on_site_guide_title(MACHINE) == "モンキー現場早見"
    assert any("380G" in line for line in guide)
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert not any(line.strip() == "早見" for line in msg.splitlines())
    assert "機械割104%" in msg

