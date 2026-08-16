from __future__ import annotations

from slot_analyzer.machine_master import MachineSpec, load_machine_specs
from slot_analyzer.setting_score import (
    SettingScoreResult,
    apply_relative_ranks,
    compute_row_setting_score,
    compute_setting_scores,
    interpolate_setting_from_denominator,
    parse_prob,
    setting_to_score,
    theoretical_combined,
)


def test_parse_prob() -> None:
    assert parse_prob("1/317.4") == 317.4
    assert parse_prob("1 / 95.2") == 95.2
    assert parse_prob(None) is None
    assert parse_prob("") is None


def test_theoretical_combined() -> None:
    assert abs(theoretical_combined(364, 455) - 202.2) < 0.5


def test_interpolate_setting_juggler() -> None:
    spec = MachineSpec(
        cd_kisyu="99120312",
        name="ジャグラー",
        machine_type="bb_rb",
        indicators=("bb_prob", "reg_prob"),
        min_games=2000,
        theoretical={
            1: {"bb": 364.0, "reg": 455.0},
            6: {"bb": 229.0, "reg": 268.0},
        },
    )
    assert interpolate_setting_from_denominator(364, spec, "bb") == 1.0
    assert interpolate_setting_from_denominator(229, spec, "bb") == 6.0
    mid = interpolate_setting_from_denominator(300, spec, "bb")
    assert mid is not None
    assert 1.0 < mid < 6.0


def test_setting_to_score() -> None:
    assert setting_to_score(1.0) == 0.0
    assert setting_to_score(6.0) == 100.0
    assert setting_to_score(3.5) == 50.0


def test_bb_rb_relative_score() -> None:
    rows = [
        {
            "shop_key": "shop",
            "date": "2026-07-10",
            "cd_kisyu": "99120312",
            "machine_type": "bb_rb",
            "confidence": "high",
            "total_g": 5000,
            "combined_prob": "1/300",
            "bb_prob": None,
            "reg_prob": None,
            "toku_ratio": None,
        },
        {
            "shop_key": "shop",
            "date": "2026-07-10",
            "cd_kisyu": "99120312",
            "machine_type": "bb_rb",
            "confidence": "high",
            "total_g": 5000,
            "combined_prob": "1/100",
            "bb_prob": None,
            "reg_prob": None,
            "toku_ratio": None,
        },
    ]
    results: list[SettingScoreResult] = []
    raw_signals: list[float | None] = []
    for row in rows:
        result, raw = compute_row_setting_score(
            machine_type="bb_rb",
            confidence="high",
            total_g=5000,
            cd_kisyu="99120312",
            combined_prob=row["combined_prob"],  # type: ignore[arg-type]
            spec=None,
        )
        results.append(result)
        raw_signals.append(raw)

    ranked = apply_relative_ranks(
        results,
        raw_signals,
        [("shop", "2026-07-10", "99120312"), ("shop", "2026-07-10", "99120312")],
    )
    assert ranked[0].setting_score == 25.0
    assert ranked[1].setting_score == 75.0
    assert ranked[1].setting_rank_pct == 75.0


def test_low_confidence_excluded() -> None:
    result, raw = compute_row_setting_score(
        machine_type="bb_rb",
        confidence="low",
        total_g=300,
        cd_kisyu="99120312",
        combined_prob="1/100",
        spec=None,
    )
    assert result.setting_score is None
    assert result.setting_score_reason == "low_games"
    assert raw is None


def test_at_relative_score() -> None:
    result_loose, raw_loose = compute_row_setting_score(
        machine_type="at",
        confidence="medium",
        total_g=1500,
        cd_kisyu="99120343",
        toku_ratio=130.0,
        spec=None,
    )
    result_tight, raw_tight = compute_row_setting_score(
        machine_type="at",
        confidence="medium",
        total_g=1500,
        cd_kisyu="99120343",
        toku_ratio=90.0,
        spec=None,
    )
    assert raw_loose is not None
    assert raw_tight is not None
    assert raw_tight > raw_loose

    ranked = apply_relative_ranks(
        [result_loose, result_tight],
        [raw_loose, raw_tight],
        [("shop", "2026-07-10", "99120343"), ("shop", "2026-07-10", "99120343")],
    )
    assert ranked[1].setting_score == 75.0


def test_compute_setting_scores_resolves_papimo_spec_by_name() -> None:
    specs = load_machine_specs()
    rows = [
        {
            "shop_key": "entertainment_omega_teramachi",
            "date": "2026-07-13",
            "machine_name": "ネオアイムジャグラーEX",
            "cd_kisyu": "225070006",
            "machine_type": "bb_rb",
            "confidence": "high",
            "total_g": 5000,
            "combined_prob": "1/130",
            "bb_prob": None,
            "reg_prob": None,
            "toku_ratio": None,
        }
    ]
    results = compute_setting_scores(rows, specs)
    assert results[0].setting_score_method == "theory"
    assert results[0].estimated_setting is not None

def test_identifiability_juggler_higher_than_proxy_toku_only() -> None:
    from slot_analyzer.setting_score import (
        compute_setting_identifiability,
        toku_max_looks_derived,
    )

    juggler = MachineSpec(
        cd_kisyu='99120312',
        name='ジャグラー',
        machine_type='bb_rb',
        indicators=('bb_prob', 'reg_prob', 'combined_prob'),
        min_games=2000,
        theoretical={
            1: {'bb': 364.0, 'reg': 455.0, 'combined': 202.0},
            6: {'bb': 229.0, 'reg': 268.0, 'combined': 127.0},
        },
    )
    weak_at = MachineSpec(
        cd_kisyu='weak',
        name='弱AT',
        machine_type='at',
        indicators=('toku_ratio',),
        min_games=2000,
        theoretical={
            1: {'toku_max': 66.0},
            6: {'toku_max': 62.0},
        },
    )
    empty = MachineSpec(
        cd_kisyu='x',
        name='空',
        machine_type='unknown',
        indicators=(),
        min_games=2000,
        theoretical={},
    )
    j = compute_setting_identifiability(juggler)
    w = compute_setting_identifiability(weak_at)
    e = compute_setting_identifiability(empty)
    assert j.level in {'high', 'medium'}
    assert j.score > w.score
    assert w.proxy_toku is True or toku_max_looks_derived(weak_at)
    assert e.level == 'none'
    assert e.score == 0.0


def test_identifiability_discounts_derived_toku() -> None:
    from slot_analyzer.setting_score import compute_setting_identifiability

    derived = MachineSpec(
        cd_kisyu='d',
        name='派生',
        machine_type='at',
        indicators=('toku_ratio', 'combined_prob'),
        min_games=2000,
        theoretical={
            1: {'combined': 300.0, 'toku_max': 100.0},
            6: {'combined': 200.0, 'toku_max': 67.0},
        },
    )
    ident = compute_setting_identifiability(derived)
    assert ident.proxy_toku is True
    assert '代理' in ''.join(ident.reasons) or ident.score < 0.5
