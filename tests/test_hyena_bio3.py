from slot_analyzer.hyena_eval import MachineContext, evaluate_machine
from slot_analyzer.hyena_payout_display import is_actionable_hyena_hit

MACHINE = "biohazard_re3"
NAME = "LﾊﾞｲｵﾊｻﾞｰﾄﾞRE：3"


def _ids(hits):
    return {h.rule_id for h in hits}


def _ctx(**kwargs):
    base = {"cd_dai": "0765", "machine_name": NAME, "cd_kisyu": "99120365"}
    base.update(kwargs)
    return MachineContext(**base)


def test_bio3_sweet_600():
    hits = evaluate_machine(_ctx(final_game=620), machine_key=MACHINE)
    assert "bio3_at_ceiling_600" in _ids(hits)
    assert "bio3_at_ceiling_700" not in _ids(hits)
    assert all(
        is_actionable_hyena_hit(h)
        for h in hits
        if h.rule_id.startswith("bio3_") and h.status != "visual"
    )


def test_bio3_sweet_700():
    hits = evaluate_machine(_ctx(final_game=720), machine_key=MACHINE)
    assert {"bio3_at_ceiling_600", "bio3_at_ceiling_700"} <= _ids(hits)


def test_bio3_thin_500_no_notify():
    hits = evaluate_machine(_ctx(final_game=520), machine_key=MACHINE)
    assert _ids(hits) == set()


def test_bio3_reset_250():
    hits = evaluate_machine(_ctx(final_game=260, is_reset=True), machine_key=MACHINE)
    assert "bio3_reset_250" in _ids(hits)


def test_bio3_cz6():
    hits = evaluate_machine(
        _ctx(final_game=100, reg_through_count=6), machine_key=MACHINE
    )
    assert "bio3_cz_through_6" in _ids(hits)
    assert "bio3_cz_through_4" not in _ids(hits)


def test_bio3_cz4():
    hits = evaluate_machine(
        _ctx(final_game=210, reg_through_count=4), machine_key=MACHINE
    )
    assert "bio3_cz_through_4" in _ids(hits)


def test_bio3_cz4_shallow_no_hit():
    hits = evaluate_machine(
        _ctx(final_game=150, reg_through_count=4), machine_key=MACHINE
    )
    assert "bio3_cz_through_4" not in _ids(hits)


def test_bio3_at_diff_m5000_0thru():
    hits = evaluate_machine(
        _ctx(final_game=90, diff_coins=-4800, reg_through_count=0),
        machine_key=MACHINE,
    )
    assert "bio3_at_diff_m5000_0thru" in _ids(hits)


def test_bio3_at_diff_m4500_0thru():
    hits = evaluate_machine(
        _ctx(final_game=180, diff_coins=-4200, reg_through_count=0),
        machine_key=MACHINE,
    )
    assert "bio3_at_diff_m4500_0thru" in _ids(hits)


def test_bio3_diff_needs_zero_through():
    hits = evaluate_machine(
        _ctx(final_game=90, diff_coins=-4800, reg_through_count=1),
        machine_key=MACHINE,
    )
    assert "bio3_at_diff_m5000_0thru" not in _ids(hits)


def test_bio3_payout_1501_sweet():
    hits = evaluate_machine(
        _ctx(
            final_game=10,
            reg_through_count=0,
            prev_at_payout_proxy=1700,
        ),
        machine_key=MACHINE,
    )
    assert "bio3_payout_1501_at_0g" in _ids(hits)


def test_bio3_payout_1501_cz_60():
    hits = evaluate_machine(
        _ctx(
            final_game=70,
            reg_through_count=0,
            prev_at_payout_proxy=1700,
        ),
        machine_key=MACHINE,
    )
    assert {"bio3_payout_1501_at_0g", "bio3_payout_1501_cz_60"} <= _ids(hits)


def test_bio3_upper_after():
    hits = evaluate_machine(
        _ctx(
            final_game=5,
            reg_through_count=0,
            upper_entry_count_proxy=1,
        ),
        machine_key=MACHINE,
    )
    assert "bio3_upper_after_0thru" in _ids(hits)


def test_bio3_ceiling_win():
    hits = evaluate_machine(
        _ctx(
            final_game=140,
            reg_through_count=0,
            prev_at_zone_g_proxy=950,
        ),
        machine_key=MACHINE,
    )
    assert "bio3_ceiling_win_0thru" in _ids(hits)


def test_bio3_diff_plus_1000():
    hits = evaluate_machine(
        _ctx(final_game=190, diff_coins=1200, reg_through_count=0),
        machine_key=MACHINE,
    )
    assert "bio3_at_diff_p1000_0thru" in _ids(hits)


def test_bio3_cz_diff_after_reg():
    hits = evaluate_machine(
        _ctx(
            final_game=110,
            diff_coins=-4800,
            last_nmk_status="REG",
            reg_through_count=2,
        ),
        machine_key=MACHINE,
    )
    assert "bio3_cz_diff_m5000_after_reg" in _ids(hits)


def test_bio3_alt_cd_kisyu():
    hits = evaluate_machine(
        _ctx(final_game=620, cd_kisyu="226040000"),
        machine_key=MACHINE,
    )
    assert "bio3_at_ceiling_600" in _ids(hits)
