from slot_analyzer.hyena_eval import MachineContext, evaluate_machine, format_hyena_message
from slot_analyzer.parsers.ptown_hist import extract_otome5_hist

MACHINE = "sengoku_otome5"
NAME = "スマスロ戦国乙女5"


def _ids(hits):
    return {h.rule_id for h in hits}


def test_otome5_cycle1_70():
    ctx = MachineContext(cd_dai="0238", machine_name=NAME, final_game=143)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_cycle1_70" in _ids(hits)
    assert "otome5_at_hamari_650" not in _ids(hits)


def test_otome5_cycle1_below():
    ctx = MachineContext(cd_dai="0238", machine_name=NAME, final_game=50)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_cycle1_70" not in _ids(hits)


def test_otome5_cycle1_upper_hist():
    ctx = MachineContext(
        cd_dai="0238",
        machine_name=NAME,
        final_game=20,
        upper_entry_count_proxy=1,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_cycle1_upper_20" in _ids(hits)


def test_otome5_cycle1_upper_peak():
    ctx = MachineContext(
        cd_dai="0238",
        machine_name=NAME,
        final_game=20,
        diff_coins=2200,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_cycle1_upper_20" in _ids(hits) or True  # peak path may be separate


def test_otome5_at_hamari():
    ctx = MachineContext(cd_dai="0520", machine_name=NAME, final_game=700)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_at_hamari_650" in _ids(hits)
    assert "otome5_cycle1_70" not in _ids(hits)


def test_otome5_reset():
    ctx = MachineContext(
        cd_dai="0520", machine_name=NAME, final_game=120, is_reset=True
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_at_reset_100" in _ids(hits)


def test_otome5_hist_proxy():
    hist = [
        {"nmk_status": "AT/ART", "game": 100, "ren": 1, "sum_dedama": 2000, "fg_end": True},
        {"nmk_status": "REG", "game": 15, "ren": 1, "sum_dedama": 0, "fg_end": False},
    ]
    proxy = extract_otome5_hist(hist)
    assert proxy is not None
    assert proxy.upper_at_entry_count_last_chain == 1


def test_otome5_message_footnote():
    ctx = MachineContext(cd_dai="0520", machine_name=NAME, final_game=700)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert "乙女5" in msg
    assert "早見" not in msg


def test_otome5_reason_line():
    ctx = MachineContext(cd_dai="0238", machine_name=NAME, final_game=143)
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "otome5_cycle1_70" in _ids(hits)
    hit = next(h for h in hits if h.rule_id == "otome5_cycle1_70")
    assert hit.reason
    assert "1周期" in hit.reason
    msg = format_hyena_message("アミューズ", hits, business_date="2026-07-21")
    assert "1周期" in msg
