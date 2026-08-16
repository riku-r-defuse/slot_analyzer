"""tokyo ghoul kuu pt rules"""
from __future__ import annotations

from slot_analyzer.hyena_eval import MachineContext, evaluate_machine
from slot_analyzer.hyena_rules import clear_hyena_rules_cache, load_hyena_rules


def _ghoul(ctx: MachineContext) -> set[str]:
    return {h.rule_id for h in evaluate_machine(ctx, machine_key="tokyo_ghoul")}


def test_kuu_12_single_ren_ready() -> None:
    clear_hyena_rules_cache()
    hit_ids = _ghoul(
        MachineContext(
            cd_dai="0100",
            machine_name="L東京喰種",
            final_game=200,
            prev_at_ren_proxy=1,
            reg_through_count=12,
        )
    )
    assert "tokyo_ghoul_kuu_12_kakenuke" in hit_ids
    assert "tokyo_ghoul_kuu_14_2ren" not in hit_ids


def test_kuu_12_needs_through_12() -> None:
    clear_hyena_rules_cache()
    assert "tokyo_ghoul_kuu_12_kakenuke" not in _ghoul(
        MachineContext(
            cd_dai="0100",
            machine_name="L東京喰種",
            final_game=500,
            prev_at_ren_proxy=1,
            reg_through_count=11,
        )
    )


def test_kuu_12_not_when_2ren() -> None:
    clear_hyena_rules_cache()
    assert "tokyo_ghoul_kuu_12_kakenuke" not in _ghoul(
        MachineContext(
            cd_dai="0100",
            machine_name="L東京喰種",
            final_game=200,
            prev_at_ren_proxy=2,
            reg_through_count=12,
        )
    )


def test_kuu_14_2ren_ready() -> None:
    clear_hyena_rules_cache()
    hit_ids = _ghoul(
        MachineContext(
            cd_dai="0101",
            machine_name="L東京喰種",
            final_game=100,
            prev_at_ren_proxy=2,
            reg_through_count=14,
        )
    )
    assert "tokyo_ghoul_kuu_14_2ren" in hit_ids
    assert "tokyo_ghoul_kuu_12_kakenuke" not in hit_ids


def test_kuu_14_needs_through_14() -> None:
    clear_hyena_rules_cache()
    assert "tokyo_ghoul_kuu_14_2ren" not in _ghoul(
        MachineContext(
            cd_dai="0101",
            machine_name="L東京喰種",
            final_game=100,
            prev_at_ren_proxy=3,
            reg_through_count=13,
        )
    )


def test_kuu_no_hit_without_ren() -> None:
    clear_hyena_rules_cache()
    assert not {
        "tokyo_ghoul_kuu_12_kakenuke",
        "tokyo_ghoul_kuu_14_2ren",
    } & _ghoul(
        MachineContext(
            cd_dai="0100",
            machine_name="L東京喰種",
            final_game=200,
            prev_at_payout_proxy=350,
            reg_through_count=20,
        )
    )


def test_kuu_rules_use_ren() -> None:
    clear_hyena_rules_cache()
    machine = load_hyena_rules()["machines"]["tokyo_ghoul"]
    by_id = {r["id"]: r for r in machine["notify_rules"]}
    assert by_id["tokyo_ghoul_kuu_12_kakenuke"]["status"] == "ready"
    assert by_id["tokyo_ghoul_kuu_14_2ren"]["status"] == "ready"
    assert by_id["tokyo_ghoul_kuu_12_kakenuke"]["when"]["prev_at_ren_proxy_max"] == 1
    assert by_id["tokyo_ghoul_kuu_14_2ren"]["when"]["prev_at_ren_proxy_min"] == 2
