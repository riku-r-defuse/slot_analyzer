from __future__ import annotations

from slot_analyzer.machine_master import (
    find_spec_for_record,
    load_machine_specs,
    resolve_toku_max_for_ratio,
)
from slot_analyzer.parsers.ptown_parser import estimate_toku_ratio
from slot_analyzer.setting_score import parse_prob, theoretical_combined


def format_hit_prob(total_g: int | None, hit_count: int | None) -> str | None:
    """回数と総Gからぱちタウン形式の確率文字列 (1/317.4) を作る。"""
    if total_g is None or hit_count is None or hit_count <= 0 or total_g <= 0:
        return None
    denom = round(total_g / hit_count, 1)
    if denom <= 0:
        return None
    if denom == int(denom):
        return f"1/{int(denom)}"
    return f"1/{denom}"


def compute_prob_fields(
    *,
    machine_type: str | None,
    total_g: int | None,
    bb_count: int | None,
    reg_count: int | None,
    bonus_count: int | None,
    bb_prob: str | None = None,
    reg_prob: str | None = None,
    combined_prob: str | None = None,
) -> dict[str, str | None]:
    """PAPIMO詳細の回数から BB/REG/合成確率を補完する（ぱちタウン詳細と同等）。"""
    resolved_bb = bb_prob or format_hit_prob(total_g, bb_count)
    resolved_reg = reg_prob or format_hit_prob(total_g, reg_count)
    resolved_combined = combined_prob

    if resolved_combined is None:
        bb_value = parse_prob(resolved_bb)
        reg_value = parse_prob(resolved_reg)
        if bb_value is not None and reg_value is not None:
            resolved_combined = f"1/{round(theoretical_combined(bb_value, reg_value), 1)}"
        elif machine_type == "at":
            at_prob = resolved_bb or format_hit_prob(
                total_g,
                bb_count if bb_count and bb_count > 0 else bonus_count,
            )
            resolved_bb = at_prob

    return {
        "bb_prob": resolved_bb,
        "reg_prob": resolved_reg,
        "combined_prob": resolved_combined,
    }


def resolve_effective_toku_count(
    *,
    machine_type: str | None,
    toku_count: int | None,
    bonus_count: int | None,
) -> int | None:
    """ぱちタウンに近い初当たり回数を選ぶ。

    AT系: ソート表の初当たり数（toku_count）を優先
    BB/RB系: toku_count がなければ bonus_count
    """
    if machine_type == "at":
        if toku_count is not None and toku_count > 0:
            return toku_count
        return bonus_count
    if toku_count is not None and toku_count > 0:
        return toku_count
    return bonus_count


def compute_papimo_fields(
    *,
    machine_name: str,
    papimo_cd_kisyu: str | None,
    machine_type: str | None,
    toku_count: int | None,
    bonus_count: int | None,
    total_g: int | None,
    specs: dict | None = None,
) -> dict[str, int | float | str | None]:
    catalog = specs if specs is not None else load_machine_specs()
    spec = find_spec_for_record(
        machine_name=machine_name,
        papimo_cd_kisyu=papimo_cd_kisyu,
        specs=catalog,
    )
    resolved_type = spec.machine_type if spec is not None else machine_type
    toku_max = resolve_toku_max_for_ratio(spec)
    effective_toku = resolve_effective_toku_count(
        machine_type=resolved_type,
        toku_count=toku_count,
        bonus_count=bonus_count,
    )
    return {
        "toku_max": toku_max,
        "estimated_total_g": total_g,
        "toku_ratio": estimate_toku_ratio(effective_toku, toku_max, total_g),
        "machine_type": resolved_type,
    }
