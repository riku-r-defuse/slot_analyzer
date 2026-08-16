from __future__ import annotations

from typing import Literal

MachineType = Literal["bb_rb", "at", "unknown"]

MACHINE_TYPE_LABELS: dict[MachineType, str] = {
    "bb_rb": "BB/RB",
    "at": "AT",
    "unknown": "不明",
}

SETTING_INDICATOR_FIELDS: dict[MachineType, tuple[str, ...]] = {
    "bb_rb": ("bb_prob", "reg_prob", "combined_prob"),
    "at": ("toku_ratio", "toku_count", "toku_max"),
    "unknown": (),
}


def classify_machine_type(
    *,
    bb_count: int | None = None,
    bb_prob: str | None = None,
    toku_count: int | None = None,
    bonus_count: int | None = None,
) -> MachineType:
    """台データから設定判別に使う指標系統を推定する。

    BB/RB型: BIG回数またはBIG/AT確率が出る
    AT型: 初当たり比率体系（toku_ratio）を使う
    """
    if bb_count is not None or _has_text(bb_prob):
        return "bb_rb"
    if toku_count is not None or bonus_count is not None:
        return "at"
    return "unknown"


def machine_type_label(machine_type: MachineType | str | None) -> str:
    if machine_type in MACHINE_TYPE_LABELS:
        return MACHINE_TYPE_LABELS[machine_type]  # type: ignore[index]
    return MACHINE_TYPE_LABELS["unknown"]


def setting_indicator_fields(machine_type: MachineType | str | None) -> tuple[str, ...]:
    if machine_type in SETTING_INDICATOR_FIELDS:
        return SETTING_INDICATOR_FIELDS[machine_type]  # type: ignore[index]
    return SETTING_INDICATOR_FIELDS["unknown"]


def _has_text(value: str | None) -> bool:
    return bool(value and value.strip())
