"""SQLite 上の ptown_machine_daily から詳細相当データを読む（ライブ取得失敗時）."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from slot_analyzer.config import load_config
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord


def _db_path() -> Path:
    return load_config().storage.sqlite_path


def _ensure_hist_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(ptown_machine_daily)").fetchall()
    }
    for column in (
        "prev_at_payout_proxy",
        "prev_at_zone_g_proxy",
        "prev_at_ren_proxy",
        "prev_prev_at_payout_proxy",
        "prev_prev_at_zone_g_proxy",
        "prev_prev_prev_at_payout_proxy",
        "prev_prev_prev_at_zone_g_proxy",
        "first_hit_game_proxy",
        "first_cz_hit_game_proxy",
        "first_at_hit_game_proxy",
        "first_reg_hit_game_proxy",
        "reg_through_count",
        "upper_entry_count_proxy",
        "kokuen_absorb_count",
        "final_upper_payout_proxy",
    ):
        if column not in columns:
            conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER")
    for column in (
        "prev_at_kakenuke_flag",
        "is_shortened_proxy",
        "cycle_1_reached_proxy",
        "cycle_2_reached_proxy",
    ):
        if column not in columns:
            conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER")
    if "last_nmk_status" not in columns:
        conn.execute("ALTER TABLE ptown_machine_daily ADD COLUMN last_nmk_status TEXT")


def _resolve_cache_date(
    conn: sqlite3.Connection,
    shop_key: str,
    preferred: date,
    *,
    cd_dai_list: list[str] | None = None,
) -> date:
    params: list[object] = [shop_key, preferred.isoformat()]
    dai_clause = ""
    if cd_dai_list:
        placeholders = ",".join("?" for _ in cd_dai_list)
        dai_clause = f" AND cd_dai IN ({placeholders})"
        params.extend(cd_dai_list)
    row = conn.execute(
        f"""
        SELECT 1 FROM ptown_machine_daily
        WHERE shop_key = ? AND date = ? AND is_detail_complete = 1{dai_clause}
        LIMIT 1
        """,
        params,
    ).fetchone()
    if row:
        return preferred
    fallback_params: list[object] = [shop_key]
    fallback_dai = ""
    if cd_dai_list:
        placeholders = ",".join("?" for _ in cd_dai_list)
        fallback_dai = f" AND cd_dai IN ({placeholders})"
        fallback_params.extend(cd_dai_list)
    max_row = conn.execute(
        f"""
        SELECT MAX(date) FROM ptown_machine_daily
        WHERE shop_key = ? AND is_detail_complete = 1{fallback_dai}
        """,
        fallback_params,
    ).fetchone()
    if max_row and max_row[0]:
        return date.fromisoformat(str(max_row[0]))
    return preferred


def _row_to_record(shop_key: str, row: sqlite3.Row) -> MachineDetailRecord:
    biz = date.fromisoformat(str(row["date"]))
    keys = set(row.keys())
    return MachineDetailRecord(
        shop_key=shop_key,
        business_date=biz,
        cd_dai=str(row["cd_dai"]),
        cd_kisyu=str(row["cd_kisyu"] or ""),
        machine_name=str(row["machine_name"] or ""),
        bai=float(row["bai"] or 0),
        total_g=row["total_g"],
        bb_count=row["bb_count"],
        reg_count=row["reg_count"],
        bonus_count=row["bonus_count"],
        diff_coins=row["diff_coins"],
        final_game=row["final_game"],
        max_payout=row["max_payout"],
        cd_dai_prev=row["cd_dai_prev"],
        cd_dai_next=row["cd_dai_next"],
        fg_new=row["fg_new"],
        machine_type=row["machine_type"] or "unknown",
        prev_at_payout_proxy=row["prev_at_payout_proxy"],
        prev_at_zone_g_proxy=row["prev_at_zone_g_proxy"],
        prev_at_ren_proxy=row["prev_at_ren_proxy"],
        prev_prev_at_payout_proxy=(
            row["prev_prev_at_payout_proxy"]
            if "prev_prev_at_payout_proxy" in keys
            else None
        ),
        prev_prev_at_zone_g_proxy=(
            row["prev_prev_at_zone_g_proxy"]
            if "prev_prev_at_zone_g_proxy" in keys
            else None
        ),
        prev_prev_prev_at_payout_proxy=(
            row["prev_prev_prev_at_payout_proxy"]
            if "prev_prev_prev_at_payout_proxy" in keys
            else None
        ),
        prev_prev_prev_at_zone_g_proxy=(
            row["prev_prev_prev_at_zone_g_proxy"]
            if "prev_prev_prev_at_zone_g_proxy" in keys
            else None
        ),
        first_hit_game_proxy=(
            row["first_hit_game_proxy"] if "first_hit_game_proxy" in keys else None
        ),
        first_cz_hit_game_proxy=(
            row["first_cz_hit_game_proxy"] if "first_cz_hit_game_proxy" in keys else None
        ),
        first_at_hit_game_proxy=(
            row["first_at_hit_game_proxy"] if "first_at_hit_game_proxy" in keys else None
        ),
        first_reg_hit_game_proxy=(
            row["first_reg_hit_game_proxy"] if "first_reg_hit_game_proxy" in keys else None
        ),
        reg_through_count=row["reg_through_count"] if "reg_through_count" in keys else None,
        last_nmk_status=row["last_nmk_status"] if "last_nmk_status" in keys else None,
        prev_at_kakenuke_flag=(
            bool(row["prev_at_kakenuke_flag"])
            if "prev_at_kakenuke_flag" in keys and row["prev_at_kakenuke_flag"] is not None
            else None
        ),
        upper_entry_count_proxy=(
            row["upper_entry_count_proxy"] if "upper_entry_count_proxy" in keys else None
        ),
        kokuen_absorb_count=(
            row["kokuen_absorb_count"] if "kokuen_absorb_count" in keys else None
        ),
        is_shortened_proxy=(
            bool(row["is_shortened_proxy"])
            if "is_shortened_proxy" in keys and row["is_shortened_proxy"] is not None
            else None
        ),
        final_upper_payout_proxy=(
            row["final_upper_payout_proxy"]
            if "final_upper_payout_proxy" in keys
            else None
        ),
        cycle_1_reached_proxy=(
            bool(row["cycle_1_reached_proxy"])
            if "cycle_1_reached_proxy" in keys and row["cycle_1_reached_proxy"] is not None
            else None
        ),
        cycle_2_reached_proxy=(
            bool(row["cycle_2_reached_proxy"])
            if "cycle_2_reached_proxy" in keys and row["cycle_2_reached_proxy"] is not None
            else None
        ),
    )


def load_cached_god_by_kisyu(
    shop_key: str,
    cd_kisyu: str | list[str],
    business_date: date,
) -> tuple[dict[str, MachineDetailRecord], date]:
    """SQLite のみで対象機種の詳細を読む（cache-only 用）."""
    path = _db_path()
    if not path.exists():
        return {}, business_date

    codes = [cd_kisyu] if isinstance(cd_kisyu, str) else list(cd_kisyu)
    codes = [str(c) for c in codes if c]
    if not codes:
        return {}, business_date

    placeholders = ",".join("?" for _ in codes)
    query = f"""
        SELECT date, cd_dai, cd_kisyu, machine_name, bai,
               total_g, bb_count, reg_count, bonus_count,
               diff_coins, final_game, max_payout,
               cd_dai_prev, cd_dai_next, fg_new, machine_type,
               prev_at_payout_proxy, prev_at_zone_g_proxy, prev_at_ren_proxy,
               prev_prev_at_payout_proxy, prev_prev_at_zone_g_proxy,
               prev_prev_prev_at_payout_proxy, prev_prev_prev_at_zone_g_proxy,
               first_hit_game_proxy, first_cz_hit_game_proxy,
               first_at_hit_game_proxy, first_reg_hit_game_proxy,
               reg_through_count, last_nmk_status,
               prev_at_kakenuke_flag, upper_entry_count_proxy,
               kokuen_absorb_count, is_shortened_proxy,
               final_upper_payout_proxy, cycle_1_reached_proxy, cycle_2_reached_proxy
        FROM ptown_machine_daily
        WHERE shop_key = ?
          AND date = ?
          AND cd_kisyu IN ({placeholders})
          AND is_detail_complete = 1
    """
    records: dict[str, MachineDetailRecord] = {}
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_hist_columns(conn)
        resolved = _resolve_cache_date(conn, shop_key, business_date)
        params: list[object] = [shop_key, resolved.isoformat(), *codes]
        for row in conn.execute(query, params):
            rec = _row_to_record(shop_key, row)
            records[rec.cd_dai] = rec
    return records, resolved


def load_cached_details(
    shop_key: str,
    cd_dai_list: list[str],
    business_date: date,
) -> dict[str, MachineDetailRecord]:
    path = _db_path()
    if not path.exists() or not cd_dai_list:
        return {}

    placeholders = ",".join("?" for _ in cd_dai_list)
    query = f"""
        SELECT date, cd_dai, cd_kisyu, machine_name, bai,
               total_g, bb_count, reg_count, bonus_count,
               diff_coins, final_game, max_payout,
               cd_dai_prev, cd_dai_next, fg_new, machine_type,
               prev_at_payout_proxy, prev_at_zone_g_proxy, prev_at_ren_proxy,
               prev_prev_at_payout_proxy, prev_prev_at_zone_g_proxy,
               prev_prev_prev_at_payout_proxy, prev_prev_prev_at_zone_g_proxy,
               first_hit_game_proxy, first_cz_hit_game_proxy,
               first_at_hit_game_proxy, first_reg_hit_game_proxy,
               reg_through_count, last_nmk_status,
               prev_at_kakenuke_flag, upper_entry_count_proxy,
               kokuen_absorb_count, is_shortened_proxy,
               final_upper_payout_proxy, cycle_1_reached_proxy, cycle_2_reached_proxy
        FROM ptown_machine_daily
        WHERE shop_key = ?
          AND date = ?
          AND cd_dai IN ({placeholders})
          AND is_detail_complete = 1
    """
    params: list[object] = [shop_key, business_date.isoformat(), *cd_dai_list]
    records: dict[str, MachineDetailRecord] = {}
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_hist_columns(conn)
        resolved = _resolve_cache_date(conn, shop_key, business_date, cd_dai_list=cd_dai_list)
        params[1] = resolved.isoformat()
        for row in conn.execute(query, params):
            rec = _row_to_record(shop_key, row)
            records[rec.cd_dai] = rec
    return records
