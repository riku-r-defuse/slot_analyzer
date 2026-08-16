from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from slot_analyzer.machine_type import MachineType, classify_machine_type
from slot_analyzer.parsers.ptown_hist import (
    extract_bio3_hist,
    extract_earliest_at_hit_game,
    extract_earliest_cz_hit_game,
    extract_earliest_hit_game,
    extract_earliest_reg_hit_game,
    extract_kabaneri_hist,
    extract_kaguya_hist,
    extract_last_completed_at,
    extract_prev_prev_completed_at,
    extract_prev3_completed_at,
    extract_otome5_hist,
    extract_reg_through,
    is_bio3_machine,
)
from slot_analyzer.parsers.ptown_parser import parse_ymd_biz


@dataclass(frozen=True)
class MachineDetailRecord:
    shop_key: str
    business_date: date
    cd_dai: str
    cd_kisyu: str
    machine_name: str
    bai: float
    total_g: int | None
    bb_count: int | None
    reg_count: int | None
    bonus_count: int | None
    diff_coins: int | None = None
    bb_prob: str | None = None
    reg_prob: str | None = None
    combined_prob: str | None = None
    final_game: int | None = None
    max_payout: int | None = None
    cd_dai_prev: str | None = None
    cd_dai_next: str | None = None
    fg_new: int | None = None
    machine_type: MachineType = "unknown"
    prev_at_payout_proxy: int | None = None
    prev_at_zone_g_proxy: int | None = None
    prev_at_ren_proxy: int | None = None
    prev_prev_at_payout_proxy: int | None = None
    prev_prev_at_zone_g_proxy: int | None = None
    prev_prev_prev_at_payout_proxy: int | None = None
    prev_prev_prev_at_zone_g_proxy: int | None = None
    first_hit_game_proxy: int | None = None
    first_cz_hit_game_proxy: int | None = None
    first_at_hit_game_proxy: int | None = None
    first_reg_hit_game_proxy: int | None = None
    reg_through_count: int | None = None
    last_nmk_status: str | None = None
    prev_at_kakenuke_flag: bool | None = None
    upper_entry_count_proxy: int | None = None
    kokuen_absorb_count: int | None = None
    is_shortened_proxy: bool | None = None
    final_upper_payout_proxy: int | None = None
    cycle_1_reached_proxy: bool | None = None
    cycle_2_reached_proxy: bool | None = None
    kaguya_reg_through: int | None = None
    kaguya_cz_through: int | None = None
    kaguya_total_through: int | None = None


TITLE_ALIASES = {
    "total_g": ("累計ゲーム", "総回転数", "総G", "G数"),
    "bb_count": ("BIG", "BB"),
    "reg_count": ("REG", "RB"),
    "bonus_count": ("BONUS", "初当たり"),
    "bb_prob": ("BIG確率", "BB確率"),
    "reg_prob": ("REG確率", "RB確率"),
    "combined_prob": ("合成確率",),
    "final_game": ("最終ゲーム",),
    "max_payout": ("最大放出数",),
}


def _row_map(data_rows: list[Any]) -> dict[str, list[Any]]:
    rows: dict[str, list[Any]] = {}
    for row in data_rows:
        if not row or not row.get("title"):
            continue
        rows[str(row["title"])] = list(row.get("item") or [])
    return rows


def _normalize_ymd_int(ymd: Any) -> int | None:
    if ymd is None:
        return None
    if isinstance(ymd, int):
        return ymd
    if isinstance(ymd, str) and ymd.isdigit():
        return int(ymd)
    return None


def _graph_diff_map(graphs: list[Any]) -> dict[int, int]:
    diff_by_ymd: dict[int, int] = {}
    for graph in graphs or []:
        ymd = _normalize_ymd_int(graph.get("YMD_biz"))
        if ymd is None:
            continue
        datas = (graph.get("src") or {}).get("datas") or []
        value: int | None = None
        for point in reversed(datas):
            if point.get("L") and "value" in point:
                raw = point.get("value")
                if raw is None or raw == "":
                    continue
                try:
                    value = int(raw)
                except (TypeError, ValueError):
                    continue
                break
        if value is None:
            for point in reversed(datas):
                if "value" in point:
                    raw = point.get("value")
                    if raw is None or raw == "":
                        continue
                    try:
                        value = int(raw)
                    except (TypeError, ValueError):
                        continue
                    break
        if value is not None:
            diff_by_ymd[ymd] = value
    return diff_by_ymd


def _pick_value(rows: dict[str, list[Any]], aliases: tuple[str, ...], offset: int) -> int | None:
    for title in aliases:
        values = rows.get(title)
        if not values or offset >= len(values):
            continue
        value = values[offset]
        if value is None or value == "":
            continue
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.replace(".", "", 1).isdigit():
            return int(float(value))
    return None


def _pick_text(rows: dict[str, list[Any]], aliases: tuple[str, ...], offset: int) -> str | None:
    for title in aliases:
        values = rows.get(title)
        if not values or offset >= len(values):
            continue
        value = values[offset]
        if value is None or value == "":
            continue
        return str(value).strip()
    return None


def parse_m06_detail(
    payload: dict[str, Any],
    *,
    shop_key: str,
    allowed_bai: tuple[float, ...] | None = None,
) -> list[MachineDetailRecord]:
    ki = payload.get("Ki") or {}
    if int(ki.get("cd_ps", 0)) != 2:
        return []
    if allowed_bai is not None and float(ki.get("bai", 0)) not in allowed_bai:
        return []

    dai = payload.get("Dai") or {}
    rows = _row_map(payload.get("Data") or [])
    menu = payload.get("Menu") or []
    diff_by_ymd = _graph_diff_map(payload.get("Graph") or [])
    cd_dai_prev = str(dai["cd_dai_prev"]) if dai.get("cd_dai_prev") else None
    cd_dai_next = str(dai["cd_dai_next"]) if dai.get("cd_dai_next") else None
    fg_new = _to_flag_int(ki.get("fg_new"))
    hist_raw = payload.get("Hist") or []
    machine_name_ki = str(ki.get("name", ""))
    cd_kisyu_ki = str(ki.get("cd_kisyu", ""))
    hist_proxy_today = extract_last_completed_at(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    hist_prev_prev_today = extract_prev_prev_completed_at(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    hist_prev3_today = extract_prev3_completed_at(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    reg_through_today = extract_reg_through(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    first_hit_today = extract_earliest_hit_game(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    first_cz_hit_today = extract_earliest_cz_hit_game(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    first_at_hit_today = extract_earliest_at_hit_game(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )
    first_reg_hit_today = extract_earliest_reg_hit_game(
        hist_raw, machine_name=machine_name_ki, cd_kisyu=cd_kisyu_ki
    )

    records: list[MachineDetailRecord] = []
    for day in menu:
        if not day or not day.get("visibility", True):
            continue
        raw_dd = day.get("dd", 0)
        if raw_dd is None or raw_dd == "":
            continue
        try:
            offset = int(raw_dd)
        except (TypeError, ValueError):
            continue
        ymd = day.get("YMD_biz") or payload.get("YMD_biz")
        if ymd is None:
            continue

        bb_count = _pick_value(rows, TITLE_ALIASES["bb_count"], offset)
        if bb_count is None:
            bb_count = _pick_value(rows, ("AT",), offset)

        bb_prob = _pick_text(rows, TITLE_ALIASES["bb_prob"], offset)
        if not bb_prob:
            bb_prob = _pick_text(rows, ("AT確率",), offset)

        reg_count = _pick_value(rows, TITLE_ALIASES["reg_count"], offset)
        bonus_count = _pick_value(rows, TITLE_ALIASES["bonus_count"], offset)
        reg_prob = _pick_text(rows, TITLE_ALIASES["reg_prob"], offset)
        combined_prob = _pick_text(rows, TITLE_ALIASES["combined_prob"], offset)
        final_game = _pick_value(rows, TITLE_ALIASES["final_game"], offset)

        ymd_int = _normalize_ymd_int(ymd)
        hist_proxy = hist_proxy_today if offset == 0 else None
        hist_prev_prev = hist_prev_prev_today if offset == 0 else None
        hist_prev3 = hist_prev3_today if offset == 0 else None
        reg_through = reg_through_today if offset == 0 else None
        machine_name = str(ki.get("name", ""))
        cd_kisyu = str(ki.get("cd_kisyu", ""))
        is_otome5 = _is_otome5_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
        is_kaguya = _is_kaguya_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
        is_kabaneri = _is_kabaneri_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
        is_bio3 = _is_bio3_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
        kabaneri = (
            extract_kabaneri_hist(hist_raw, final_game=final_game)
            if offset == 0 and is_kabaneri
            else None
        )
        otome5 = (
            extract_otome5_hist(hist_raw) if offset == 0 and is_otome5 else None
        )
        kaguya = extract_kaguya_hist(hist_raw) if offset == 0 and is_kaguya else None
        bio3 = extract_bio3_hist(hist_raw) if offset == 0 and is_bio3 else None
        upper_entry = None
        if otome5 is not None:
            upper_entry = otome5.upper_at_entry_count_last_chain
        elif kabaneri is not None:
            upper_entry = kabaneri.upper_entry_count_last_chain
        elif bio3 is not None and bio3.applicable:
            upper_entry = 1 if bio3.upper_after_proxy else 0
        records.append(
            MachineDetailRecord(
                shop_key=shop_key,
                business_date=parse_ymd_biz(ymd),
                cd_dai=str(dai.get("cd_dai", "")),
                cd_kisyu=cd_kisyu,
                machine_name=machine_name,
                bai=float(ki.get("bai", 0)),
                total_g=_pick_value(rows, TITLE_ALIASES["total_g"], offset),
                bb_count=bb_count,
                reg_count=reg_count,
                bonus_count=bonus_count,
                diff_coins=diff_by_ymd.get(ymd_int) if ymd_int is not None else None,
                bb_prob=bb_prob,
                reg_prob=reg_prob,
                combined_prob=combined_prob,
                final_game=final_game,
                max_payout=_pick_value(rows, TITLE_ALIASES["max_payout"], offset),
                cd_dai_prev=cd_dai_prev,
                cd_dai_next=cd_dai_next,
                fg_new=fg_new,
                machine_type=classify_machine_type(
                    bb_count=bb_count,
                    bb_prob=bb_prob,
                    bonus_count=bonus_count,
                ),
                prev_at_payout_proxy=hist_proxy.payout if hist_proxy else None,
                prev_at_zone_g_proxy=hist_proxy.zone_g if hist_proxy else None,
                prev_at_ren_proxy=hist_proxy.ren_max if hist_proxy else None,
                prev_prev_at_payout_proxy=(
                    hist_prev_prev.payout if hist_prev_prev else None
                ),
                prev_prev_at_zone_g_proxy=(
                    hist_prev_prev.zone_g if hist_prev_prev else None
                ),
                prev_prev_prev_at_payout_proxy=(
                    hist_prev3.payout if hist_prev3 else None
                ),
                prev_prev_prev_at_zone_g_proxy=(
                    hist_prev3.zone_g if hist_prev3 else None
                ),
                first_hit_game_proxy=first_hit_today if offset == 0 else None,
                first_cz_hit_game_proxy=first_cz_hit_today if offset == 0 else None,
                first_at_hit_game_proxy=first_at_hit_today if offset == 0 else None,
                first_reg_hit_game_proxy=first_reg_hit_today if offset == 0 else None,
                reg_through_count=(
                    reg_through.through_count if reg_through and reg_through.applicable else None
                ),
                last_nmk_status=reg_through.last_nmk_status if reg_through else None,
                prev_at_kakenuke_flag=(
                    kabaneri.prev_at_kakenuke if kabaneri is not None else None
                ),
                upper_entry_count_proxy=upper_entry,
                kokuen_absorb_count=kabaneri.kokuen_absorb_count if kabaneri else None,
                is_shortened_proxy=kabaneri.is_shortened_proxy if kabaneri else None,
                final_upper_payout_proxy=(
                    kabaneri.final_upper_payout if kabaneri else None
                ),
                cycle_1_reached_proxy=(
                    kabaneri.cycle_1_reached_proxy if kabaneri else None
                ),
                cycle_2_reached_proxy=(
                    kabaneri.cycle_2_reached_proxy if kabaneri else None
                ),
                kaguya_reg_through=(
                    kaguya.reg_through if kaguya and kaguya.applicable else None
                ),
                kaguya_cz_through=(
                    kaguya.cz_through if kaguya and kaguya.applicable else None
                ),
                kaguya_total_through=(
                    kaguya.total_through if kaguya and kaguya.applicable else None
                ),
            )
        )

    return records


def _to_flag_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _is_otome5_machine(*, machine_name: str, cd_kisyu: str) -> bool:
    if str(cd_kisyu) in {"226050000"}:
        return True
    name = machine_name or ""
    return "戦国乙女5" in name or "業火を穿つ宿焔" in name or "宿焔の双刃" in name


def _is_kaguya_machine(*, machine_name: str, cd_kisyu: str) -> bool:
    if str(cd_kisyu) in {"224080002"}:
        return True
    name = machine_name or ""
    return "かぐや" in name


def _is_kabaneri_machine(*, machine_name: str, cd_kisyu: str) -> bool:
    if str(cd_kisyu) in {"99120354", "226020000"}:
        return True
    name = machine_name or ""
    return "カバネリ" in name or "海門" in name


def _is_bio3_machine(*, machine_name: str, cd_kisyu: str) -> bool:
    return is_bio3_machine(machine_name=machine_name, cd_kisyu=cd_kisyu)
