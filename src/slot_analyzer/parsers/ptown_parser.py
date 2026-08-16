from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from slot_analyzer.machine_type import MachineType, classify_machine_type


@dataclass(frozen=True)
class MachineModel:
    machine_name: str
    cd_kisyu: str
    bai: float
    table_numbers: tuple[str, ...]


@dataclass(frozen=True)
class MachineDailyRecord:
    shop_key: str
    business_date: date
    cd_dai: str
    cd_kisyu: str
    machine_name: str
    bai: float
    toku_count: int | None
    toku_ratio: float | None
    toku_max: int | None
    estimated_total_g: int | None = None
    machine_type: MachineType = "unknown"
    diff_coins: int | None = None


def estimate_total_g(
    toku_count: int | None,
    toku_ratio: float | None,
    toku_max: int | None,
) -> int | None:
    """初当たり回数・比率・理論値から総回転数を推定する。

    比率100%前後を基準に、games = count * max * 100 / ratio
    """
    if not toku_count or not toku_ratio or not toku_max:
        return None
    if toku_count <= 0 or toku_ratio <= 0 or toku_max <= 0:
        return None
    return round(toku_count * toku_max * 100 / toku_ratio)


def estimate_toku_ratio(
    toku_count: int | None,
    toku_max: int | None,
    total_g: int | None,
) -> float | None:
    """総回転数と初当たり情報から初当たり比率を逆算する。"""
    if not toku_count or not toku_max or not total_g:
        return None
    if toku_count <= 0 or toku_max <= 0 or total_g <= 0:
        return None
    return round(toku_count * toku_max * 100 / total_g, 1)


def parse_ymd_biz(value: int | str) -> date:
    text = str(value)
    return date(int(text[0:4]), int(text[4:6]), int(text[6:8]))


def parse_machine_index(payload: dict[str, Any]) -> list[MachineModel]:
    models: list[MachineModel] = []
    for item in payload.get("Ki", []):
        if int(item.get("cd_ps", 0)) != 2:
            continue
        cd_kisyu_list = item.get("cd_kisyu") or []
        if not cd_kisyu_list:
            continue
        table_numbers = tuple(
            str(dai["cd_dai"]) for dai in item.get("dai", []) if dai.get("cd_dai")
        )
        models.append(
            MachineModel(
                machine_name=str(item["nmk_kisyu"]),
                cd_kisyu=str(cd_kisyu_list[0]),
                bai=float(item["bai"]),
                table_numbers=table_numbers,
            )
        )
    return models


def _resolve_day_offsets(
    table: dict[str, Any],
    day_offsets: tuple[int, ...] | None,
) -> tuple[int, ...]:
    """要求オフセットと API が返す D* キーの和集合を使い、取れる日数を最大化する。"""
    discovered = tuple(
        sorted(
            int(key[1:])
            for key in table
            if key.startswith("D") and key[1:].isdigit()
        )
    )
    if day_offsets is None:
        return discovered if discovered else tuple(range(8))
    return tuple(sorted(set(day_offsets) | set(discovered)))


def parse_machine_daily(
    payload: dict[str, Any],
    *,
    shop_key: str,
    machine_name: str,
    bai: float,
    cd_kisyu: str | None = None,
    day_offsets: tuple[int, ...] | None = None,
) -> list[MachineDailyRecord]:
    default_cd_kisyu = cd_kisyu
    if default_cd_kisyu is None:
        ki_codes = payload.get("Ki", {}).get("cd_kisyu") or []
        if ki_codes:
            default_cd_kisyu = str(ki_codes[0])

    records: list[MachineDailyRecord] = []

    for table in payload.get("Dai", []):
        table_cd_kisyu = default_cd_kisyu
        offsets = _resolve_day_offsets(table, day_offsets)
        for offset in offsets:
            day_key = f"D{offset}"
            day_data = table.get(day_key)
            if not day_data:
                continue
            if day_data.get("cd_kisyu"):
                table_cd_kisyu = str(day_data["cd_kisyu"])
            elif table_cd_kisyu is None:
                continue
            toku = day_data.get("toku0") or {}
            toku_count = _to_int(toku.get("count"))
            toku_ratio = _to_float(toku.get("ratio"))
            toku_max = _to_int(toku.get("max"))
            records.append(
                MachineDailyRecord(
                    shop_key=shop_key,
                    business_date=parse_ymd_biz(day_data["YMD_biz"]),
                    cd_dai=str(day_data["cd_dai"]),
                    cd_kisyu=table_cd_kisyu,
                    machine_name=machine_name,
                    bai=bai,
                    toku_count=toku_count,
                    toku_ratio=toku_ratio,
                    toku_max=toku_max,
                    estimated_total_g=estimate_total_g(toku_count, toku_ratio, toku_max),
                    machine_type=classify_machine_type(toku_count=toku_count),
                )
            )

    return records


def _to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)
