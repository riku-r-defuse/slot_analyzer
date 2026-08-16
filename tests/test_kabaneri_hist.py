from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine
from slot_analyzer.parsers.ptown_hist import extract_kabaneri_hist

NAME = "スマスロ 甲鉄城のカバネリ 海門決戦"
MACHINE = "kabaneri_kaimon"


def _hist(*rows: dict) -> list[dict]:
    return list(rows)


def test_extract_kabaneri_kakenuke_and_shortened() -> None:
    hist = _hist(
        {
            "bonusId": 3,
            "fg_end": True,
            "ren": 1,
            "game": 120,
            "nmk_status": "AT",
            "sum_dedama": -150,
        },
        {
            "bonusId": 2,
            "fg_end": True,
            "ren": 1,
            "game": 50,
            "nmk_status": "REG",
            "sum_dedama": 100,
        },
    )
    proxy = extract_kabaneri_hist(hist)
    assert proxy is not None
    assert proxy.prev_at_kakenuke is True
    assert proxy.is_shortened_proxy is True
    assert proxy.st_kakenuke_count == 1


def test_extract_kabaneri_upper_entry_shortened() -> None:
    hist = _hist(
        {
            "bonusId": 2,
            "fg_end": True,
            "ren": 2,
            "game": 200,
            "nmk_status": "AT",
            "sum_dedama": 800,
        },
        {
            "bonusId": 1,
            "fg_end": False,
            "ren": 1,
            "game": 7,
            "nmk_status": "AT",
            "sum_dedama": 200,
        },
    )
    proxy = extract_kabaneri_hist(hist)
    assert proxy is not None
    assert proxy.upper_entry_count_last_chain == 1
    assert proxy.is_shortened_proxy is True
    assert proxy.prev_at_kakenuke is False
    assert proxy.final_upper_payout == 800


def test_extract_kabaneri_final_upper_after_early_chain() -> None:
    """連荘全体出玉ではなく、最後の上位突入以降だけを取る."""
    hist = _hist(
        {
            "bonusId": 3,
            "fg_end": True,
            "ren": 3,
            "game": 150,
            "nmk_status": "AT",
            "sum_dedama": 2200,
        },
        {
            "bonusId": 2,
            "fg_end": False,
            "ren": 2,
            "game": 8,
            "nmk_status": "AT",
            "sum_dedama": 1500,
        },
        {
            "bonusId": 1,
            "fg_end": False,
            "ren": 1,
            "game": 7,
            "nmk_status": "AT",
            "sum_dedama": 400,
        },
    )
    proxy = extract_kabaneri_hist(hist)
    assert proxy is not None
    # 累計想定: 終了2200 - 最終上位前400 = 1800
    assert proxy.final_upper_payout == 1800
    assert proxy.upper_entry_count_last_chain == 2


def test_extract_kabaneri_cycle_flags() -> None:
    # 直近ATのあとに通常区間REGがある = 現ストレッチで周期消化proxy
    hist = _hist(
        {
            "bonusId": 2,
            "fg_end": True,
            "ren": 1,
            "game": 40,
            "nmk_status": "REG",
            "sum_dedama": 50,
        },
        {
            "bonusId": 1,
            "fg_end": True,
            "ren": 1,
            "game": 80,
            "nmk_status": "AT",
            "sum_dedama": 300,
        },
    )
    shallow = extract_kabaneri_hist(hist, final_game=80)
    assert shallow is not None
    assert shallow.cycle_1_reached_proxy is True  # REG 1回
    assert shallow.cycle_2_reached_proxy is False

    deep = extract_kabaneri_hist(
        [
            {
                "bonusId": 1,
                "fg_end": True,
                "ren": 1,
                "game": 200,
                "nmk_status": "AT",
                "sum_dedama": 100,
            }
        ],
        final_game=160,
    )
    assert deep is not None
    assert deep.cycle_1_reached_proxy is True  # G>=150
    assert deep.cycle_2_reached_proxy is False


def test_extract_kabaneri_absorb_components() -> None:
    hist = _hist(
        {
            "bonusId": 4,
            "fg_end": True,
            "ren": 1,
            "game": 998,
            "nmk_status": "AT",
            "sum_dedama": 500,
        },
        {
            "bonusId": 3,
            "fg_end": True,
            "ren": 1,
            "game": 30,
            "nmk_status": "REG",
            "sum_dedama": 80,
        },
        {
            "bonusId": 2,
            "fg_end": True,
            "ren": 1,
            "game": 580,
            "nmk_status": "AT",
            "sum_dedama": -50,
        },
    )
    proxy = extract_kabaneri_hist(hist)
    assert proxy is not None
    assert proxy.rb_single_count == 1
    assert proxy.st_kakenuke_count == 1
    assert proxy.ceiling_hit_count == 1
    assert proxy.kokuen_absorb_count == 3


def test_kabaneri_kokuen_absorb_14_hit() -> None:
    ctx = MachineContext(
        cd_dai="3401",
        machine_name=NAME,
        final_game=80,
        reg_through_count=0,
        kokuen_absorb_count=14,
        is_shortened_proxy=False,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_kokuen_absorb_14" in {h.rule_id for h in hits}


def test_kabaneri_kokuen_absorb_rejects_shortened() -> None:
    ctx = MachineContext(
        cd_dai="3402",
        machine_name=NAME,
        final_game=80,
        reg_through_count=0,
        kokuen_absorb_count=14,
        is_shortened_proxy=True,
    )
    hits = evaluate_machine(ctx, machine_key=MACHINE)
    assert "kabaneri_kokuen_absorb_14" not in {h.rule_id for h in hits}
