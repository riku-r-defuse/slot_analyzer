from __future__ import annotations

from slot_analyzer.machine_master import MachineSpec
from slot_analyzer.papimo_enrichment import (
    compute_papimo_fields,
    compute_prob_fields,
    format_hit_prob,
    resolve_effective_toku_count,
)


def test_resolve_effective_toku_count_prefers_sort_count_for_at() -> None:
    assert resolve_effective_toku_count(machine_type="at", toku_count=47, bonus_count=66) == 47


def test_resolve_effective_toku_count_uses_bonus_for_bb_rb_without_sort() -> None:
    assert (
        resolve_effective_toku_count(machine_type="bb_rb", toku_count=0, bonus_count=37) == 37
    )


def test_compute_papimo_fields_uses_setting1_max() -> None:
    specs = {
        "99120343": MachineSpec(
            cd_kisyu="99120343",
            name="L北斗の拳 転生の章2",
            machine_type="at",
            indicators=("toku_ratio",),
            min_games=2000,
            theoretical={
                1: {"toku_max": 156.0},
                6: {"toku_max": 120.0},
            },
        )
    }
    fields = compute_papimo_fields(
        machine_name="スマスロ 北斗の拳 転生の章2",
        papimo_cd_kisyu="225110007",
        machine_type="bb_rb",
        toku_count=4,
        bonus_count=6,
        total_g=1148,
        specs=specs,
    )
    assert fields["toku_max"] == 156
    assert fields["toku_ratio"] == 54.4
    assert fields["machine_type"] == "at"


def test_format_hit_prob() -> None:
    assert format_hit_prob(3174, 10) == "1/317.4"
    assert format_hit_prob(900, 6) == "1/150"
    assert format_hit_prob(900, 0) is None


def test_compute_prob_fields_from_counts() -> None:
    probs = compute_prob_fields(
        machine_type="bb_rb",
        total_g=3677,
        bb_count=36,
        reg_count=18,
        bonus_count=54,
    )
    assert probs["bb_prob"] == "1/102.1"
    assert probs["reg_prob"] == "1/204.3"
    assert probs["combined_prob"] == "1/68.1"
