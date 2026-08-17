from __future__ import annotations

import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable, TypeVar

import pandas as pd

T = TypeVar("T")

from slot_analyzer.derived_fields import compute_derived, compute_score_filters, compute_strong_pick
from slot_analyzer.island_cluster import M03_AUTO_NOTE, build_island_mappings
from slot_analyzer.machine_master import load_machine_specs
from slot_analyzer.papimo_enrichment import compute_papimo_fields, compute_prob_fields
from slot_analyzer.metadata import load_event_tags, load_install_dates, load_island_assignments, load_birthday_definitions
from slot_analyzer.birthday_events import birthday_label, build_birthday_tags, find_birthday_matches
from slot_analyzer.minrepo_match import find_minrepo_rating
from slot_analyzer.parsers.minrepo_parser import DailySummary, parse_highlights
from slot_analyzer.parsers.ptown_detail_parser import MachineDetailRecord
from slot_analyzer.parsers.ptown_parser import MachineDailyRecord, MachineModel
from slot_analyzer.parsers.ptown_schedule_parser import (
    PtownVisitEvent,
    build_event_tags,
)
from slot_analyzer.setting_score import compute_setting_scores

PTOWN_AUTO_NOTE_PREFIX = "ptown_auto:"
BIRTHDAY_AUTO_NOTE_PREFIX = "birthday_auto:"


class SqliteStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._with_db_retry(self._ensure_schema, label="ensure_schema")

    def _connect(self) -> sqlite3.Connection:
        # 朝定時は複数工程・別プロセスが短時間重なりやすいので、
        # WAL + busy_timeout で database is locked を吸収する。
        conn = sqlite3.connect(self._db_path, timeout=60.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    @staticmethod
    def _with_db_retry(action: Callable[[], T], *, attempts: int = 8, label: str = "db") -> T:
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                return action()
            except sqlite3.OperationalError as exc:
                last = exc
                if "locked" not in str(exc).lower() or attempt >= attempts:
                    raise
                sleep_s = min(8.0, 0.4 * attempt)
                print(
                    f"[sqlite] {label} locked, retry {attempt}/{attempts} sleep={sleep_s:.1f}s",
                    flush=True,
                )
                time.sleep(sleep_s)
        assert last is not None
        raise last

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS minrepo_daily (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    date_label TEXT NOT NULL,
                    weekday TEXT NOT NULL,
                    detail_url TEXT NOT NULL,
                    total_diff INTEGER,
                    avg_diff INTEGER,
                    avg_g INTEGER,
                    highlights_raw TEXT NOT NULL,
                    is_event_day INTEGER NOT NULL DEFAULT 0,
                    scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (shop_key, date)
                );

                CREATE TABLE IF NOT EXISTS minrepo_machine_highlight (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    rating TEXT NOT NULL,
                    machine_name TEXT NOT NULL,
                    PRIMARY KEY (shop_key, date, rating, machine_name)
                );

                CREATE TABLE IF NOT EXISTS minrepo_tail_highlight (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    tail_digit INTEGER NOT NULL,
                    PRIMARY KEY (shop_key, date, tail_digit)
                );

                CREATE TABLE IF NOT EXISTS ptown_machine_daily (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    cd_dai TEXT NOT NULL,
                    cd_kisyu TEXT NOT NULL,
                    machine_name TEXT NOT NULL,
                    bai REAL NOT NULL,
                    toku_count INTEGER,
                    toku_ratio REAL,
                    toku_max INTEGER,
                    estimated_total_g INTEGER,
                    total_g INTEGER,
                    bb_count INTEGER,
                    reg_count INTEGER,
                    bonus_count INTEGER,
                    scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (shop_key, date, cd_dai)
                );
                CREATE TABLE IF NOT EXISTS shop_event_tag (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    tag TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (shop_key, date, tag)
                );

                CREATE TABLE IF NOT EXISTS dai_island (
                    shop_key TEXT NOT NULL,
                    cd_dai TEXT NOT NULL,
                    island_id TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (shop_key, cd_dai)
                );

                CREATE TABLE IF NOT EXISTS dai_install_date (
                    shop_key TEXT NOT NULL,
                    cd_dai TEXT NOT NULL,
                    install_date TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (shop_key, cd_dai)
                );

                CREATE TABLE IF NOT EXISTS ptown_visit_event (
                    shop_key TEXT NOT NULL,
                    date TEXT NOT NULL,
                    event_title TEXT NOT NULL,
                    visitor_name TEXT,
                    visitor_key TEXT,
                    event_type TEXT NOT NULL,
                    time_range TEXT,
                    source TEXT NOT NULL,
                    is_pr INTEGER NOT NULL DEFAULT 0,
                    announced_date TEXT,
                    note TEXT NOT NULL DEFAULT '',
                    scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (shop_key, date, event_title)
                );
                """
            )
            self._ensure_ptown_columns(conn)
            self._sync_metadata_from_config(conn)

    def _ensure_ptown_columns(self, conn: sqlite3.Connection) -> None:
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(ptown_machine_daily)").fetchall()
        }
        if "estimated_total_g" not in columns:
            conn.execute("ALTER TABLE ptown_machine_daily ADD COLUMN estimated_total_g INTEGER")
        for column in (
            "total_g",
            "bb_count",
            "reg_count",
            "bonus_count",
            "diff_coins",
            "final_game",
            "max_payout",
            "fg_new",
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
            "prev_at_kakenuke_flag",
            "upper_entry_count_proxy",
            "kokuen_absorb_count",
            "is_shortened_proxy",
            "final_upper_payout_proxy",
            "cycle_1_reached_proxy",
            "cycle_2_reached_proxy",
            "dai_tail",
            "is_detail_complete",
        ):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER")
        for column in (
            "bb_prob",
            "reg_prob",
            "combined_prob",
            "machine_type",
            "confidence",
            "weekday",
            "last_nmk_status",
        ):
            if column not in columns:
                default = "'unknown'" if column == "machine_type" else "''" if column == "weekday" else "''"
                if column == "confidence":
                    default = "'none'"
                if column == "last_nmk_status":
                    default = "NULL"
                    conn.execute(
                        f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT"
                    )
                    continue
                conn.execute(
                    f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}"
                )
        for column in ("cd_dai_prev", "cd_dai_next", "island_id", "install_date", "first_data_date"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT")
        if "days_since_first" not in columns:
            conn.execute("ALTER TABLE ptown_machine_daily ADD COLUMN days_since_first INTEGER")
        for column in ("setting_score", "estimated_setting", "setting_rank_pct"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} REAL")
        for column in ("setting_score_method", "setting_score_reason"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT")
        for column in ("high_setting_score", "positive_diff", "score_diff_match"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER")
        for column in ("strong_pick", "minrepo_tail_match", "shop_is_event_day", "is_minrepo_highlight"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} INTEGER")
        for column in ("confidence_reason", "minrepo_machine_rating", "event_tags"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT")
        # リセ/据え判定の永続記録（ハイエナ通知とは独立。傾向分析用）
        if "is_reset" not in columns:
            conn.execute(
                "ALTER TABLE ptown_machine_daily ADD COLUMN is_reset INTEGER NOT NULL DEFAULT 0"
            )
        if "reset_confidence" not in columns:
            conn.execute(
                "ALTER TABLE ptown_machine_daily ADD COLUMN reset_confidence TEXT NOT NULL DEFAULT 'none'"
            )
        for column in ("reset_reasons", "reset_rule_id", "reset_judged_at"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT")
        if "ptown_visit_day" not in columns:
            conn.execute("ALTER TABLE ptown_machine_daily ADD COLUMN ptown_visit_day INTEGER")
        for column in ("ptown_visitor", "ptown_event_titles", "ptown_event_type"):
            if column not in columns:
                conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN {column} TEXT")
        if "birthday_match" not in columns:
            conn.execute("ALTER TABLE ptown_machine_daily ADD COLUMN birthday_match INTEGER")
        if "birthday_label" not in columns:
            conn.execute(f"ALTER TABLE ptown_machine_daily ADD COLUMN birthday_label TEXT")
        self._backfill_machine_types(conn)
        self._backfill_derived_fields(conn)
        self._backfill_first_data_dates(conn)

    def _backfill_derived_fields(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            """
            SELECT shop_key, date, cd_dai, total_g, machine_type,
                   bb_count, reg_count, bonus_count, toku_count
            FROM ptown_machine_daily
            """
        ).fetchall()
        for row in rows:
            derived = compute_derived(
                business_date=row["date"],
                cd_dai=row["cd_dai"],
                total_g=row["total_g"],
                machine_type=row["machine_type"],
                bb_count=row["bb_count"],
                reg_count=row["reg_count"],
                bonus_count=row["bonus_count"],
                toku_count=row["toku_count"],
            )
            conn.execute(
                """
                UPDATE ptown_machine_daily
                SET weekday = ?, dai_tail = ?, confidence = ?, confidence_reason = ?,
                    is_detail_complete = ?
                WHERE shop_key = ? AND date = ? AND cd_dai = ?
                """,
                (
                    derived["weekday"],
                    derived["dai_tail"],
                    derived["confidence"],
                    derived["confidence_reason"],
                    derived["is_detail_complete"],
                    row["shop_key"],
                    row["date"],
                    row["cd_dai"],
                ),
            )

    def _backfill_first_data_dates(
        self,
        conn: sqlite3.Connection,
        shop_key: str | None = None,
    ) -> None:
        shop_clause = "AND shop_key = ?" if shop_key is not None else ""
        params: tuple[str, ...] = (shop_key,) if shop_key is not None else ()
        conn.execute(
            f"""
            UPDATE ptown_machine_daily
            SET first_data_date = (
                SELECT MIN(p2.date)
                FROM ptown_machine_daily p2
                WHERE p2.shop_key = ptown_machine_daily.shop_key
                  AND p2.cd_dai = ptown_machine_daily.cd_dai
                  AND p2.total_g IS NOT NULL
            )
            WHERE 1 = 1 {shop_clause}
            """,
            params,
        )
        conn.execute(
            f"""
            UPDATE ptown_machine_daily
            SET days_since_first = CASE
                WHEN first_data_date IS NULL THEN NULL
                WHEN date < first_data_date THEN NULL
                ELSE CAST(julianday(date) - julianday(first_data_date) AS INTEGER) + 1
            END
            WHERE 1 = 1 {shop_clause}
            """,
            params,
        )

    def _sync_metadata_from_config(self, conn: sqlite3.Connection) -> None:
        for tag in load_event_tags():
            conn.execute(
                """
                INSERT INTO shop_event_tag (shop_key, date, tag, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(shop_key, date, tag) DO UPDATE SET note = excluded.note
                """,
                (tag.shop_key, tag.date, tag.tag, tag.note),
            )
        for assignment in load_island_assignments():
            conn.execute(
                """
                INSERT INTO dai_island (shop_key, cd_dai, island_id, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(shop_key, cd_dai) DO UPDATE SET
                    island_id = excluded.island_id,
                    note = excluded.note
                """,
                (assignment.shop_key, assignment.cd_dai, assignment.island_id, assignment.note),
            )
        for install in load_install_dates():
            conn.execute(
                """
                INSERT INTO dai_install_date (shop_key, cd_dai, install_date, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(shop_key, cd_dai) DO UPDATE SET
                    install_date = excluded.install_date,
                    note = excluded.note
                """,
                (install.shop_key, install.cd_dai, install.install_date, install.note),
            )
        conn.execute(
            """
            UPDATE ptown_machine_daily
            SET island_id = (
                SELECT island_id FROM dai_island
                WHERE dai_island.shop_key = ptown_machine_daily.shop_key
                  AND dai_island.cd_dai = ptown_machine_daily.cd_dai
            )
            WHERE EXISTS (
                SELECT 1 FROM dai_island
                WHERE dai_island.shop_key = ptown_machine_daily.shop_key
                  AND dai_island.cd_dai = ptown_machine_daily.cd_dai
            )
            """
        )
        conn.execute(
            """
            UPDATE ptown_machine_daily
            SET install_date = (
                SELECT install_date FROM dai_install_date
                WHERE dai_install_date.shop_key = ptown_machine_daily.shop_key
                  AND dai_install_date.cd_dai = ptown_machine_daily.cd_dai
            )
            WHERE EXISTS (
                SELECT 1 FROM dai_install_date
                WHERE dai_install_date.shop_key = ptown_machine_daily.shop_key
                  AND dai_install_date.cd_dai = ptown_machine_daily.cd_dai
            )
            """
        )

    def _backfill_machine_types(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            UPDATE ptown_machine_daily
            SET machine_type = CASE
                WHEN bb_count IS NOT NULL OR bb_prob IS NOT NULL THEN 'bb_rb'
                WHEN toku_count IS NOT NULL OR bonus_count IS NOT NULL THEN 'at'
                ELSE 'unknown'
            END
            """
        )

    def save_daily_summaries(
        self,
        summaries: list[DailySummary],
        *,
        event_days: list[int] | None = None,
    ) -> int:
        event_days = event_days or []
        saved = 0

        with self._connect() as conn:
            for summary in summaries:
                is_event_day = 1 if summary.date.day in event_days else 0
                conn.execute(
                    """
                    INSERT INTO minrepo_daily (
                        shop_key, date, date_label, weekday, detail_url,
                        total_diff, avg_diff, avg_g, highlights_raw, is_event_day
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(shop_key, date) DO UPDATE SET
                        date_label = excluded.date_label,
                        weekday = excluded.weekday,
                        detail_url = excluded.detail_url,
                        total_diff = excluded.total_diff,
                        avg_diff = excluded.avg_diff,
                        avg_g = excluded.avg_g,
                        highlights_raw = excluded.highlights_raw,
                        is_event_day = excluded.is_event_day,
                        scraped_at = CURRENT_TIMESTAMP
                    """,
                    (
                        summary.shop_key,
                        summary.date.isoformat(),
                        summary.date_label,
                        summary.weekday,
                        summary.detail_url,
                        summary.total_diff,
                        summary.avg_diff,
                        summary.avg_g,
                        summary.highlights_raw,
                        is_event_day,
                    ),
                )

                conn.execute(
                    "DELETE FROM minrepo_machine_highlight WHERE shop_key = ? AND date = ?",
                    (summary.shop_key, summary.date.isoformat()),
                )
                for machine in summary.machine_highlights:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO minrepo_machine_highlight
                        (shop_key, date, rating, machine_name)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            summary.shop_key,
                            summary.date.isoformat(),
                            machine.rating,
                            machine.name,
                        ),
                    )

                conn.execute(
                    "DELETE FROM minrepo_tail_highlight WHERE shop_key = ? AND date = ?",
                    (summary.shop_key, summary.date.isoformat()),
                )
                for tail in summary.tail_highlights:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO minrepo_tail_highlight
                        (shop_key, date, tail_digit)
                        VALUES (?, ?, ?)
                        """,
                        (summary.shop_key, summary.date.isoformat(), tail),
                    )

                saved += 1

        return saved

    def refresh_minrepo_highlight_tables(self, shop_key: str) -> tuple[int, int]:
        machine_count = 0
        tail_count = 0
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT date, highlights_raw
                FROM minrepo_daily
                WHERE shop_key = ?
                """,
                (shop_key,),
            ).fetchall()

            for row in rows:
                business_date = row["date"]
                machines, tails = parse_highlights(row["highlights_raw"] or "")

                conn.execute(
                    "DELETE FROM minrepo_machine_highlight WHERE shop_key = ? AND date = ?",
                    (shop_key, business_date),
                )
                conn.execute(
                    "DELETE FROM minrepo_tail_highlight WHERE shop_key = ? AND date = ?",
                    (shop_key, business_date),
                )

                for machine in machines:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO minrepo_machine_highlight
                        (shop_key, date, rating, machine_name)
                        VALUES (?, ?, ?, ?)
                        """,
                        (shop_key, business_date, machine.rating, machine.name),
                    )
                    machine_count += 1

                for tail in tails:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO minrepo_tail_highlight
                        (shop_key, date, tail_digit)
                        VALUES (?, ?, ?)
                        """,
                        (shop_key, business_date, tail),
                    )
                    tail_count += 1

        return machine_count, tail_count

    def save_machine_daily_records(self, records: list[MachineDailyRecord]) -> int:
        saved = 0
        with self._connect() as conn:
            for record in records:
                derived = compute_derived(
                    business_date=record.business_date,
                    cd_dai=record.cd_dai,
                    total_g=None,
                    machine_type=record.machine_type,
                    toku_count=record.toku_count,
                )
                conn.execute(
                    """
                    INSERT INTO ptown_machine_daily (
                        shop_key, date, cd_dai, cd_kisyu, machine_name, bai,
                        toku_count, toku_ratio, toku_max, estimated_total_g, machine_type,
                        diff_coins, weekday, dai_tail, confidence, is_detail_complete
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(shop_key, date, cd_dai) DO UPDATE SET
                        cd_kisyu = excluded.cd_kisyu,
                        machine_name = excluded.machine_name,
                        bai = excluded.bai,
                        toku_count = COALESCE(excluded.toku_count, ptown_machine_daily.toku_count),
                        toku_ratio = COALESCE(excluded.toku_ratio, ptown_machine_daily.toku_ratio),
                        toku_max = COALESCE(excluded.toku_max, ptown_machine_daily.toku_max),
                        estimated_total_g = COALESCE(excluded.estimated_total_g, ptown_machine_daily.estimated_total_g),
                        machine_type = CASE
                            WHEN excluded.machine_type != 'unknown' THEN excluded.machine_type
                            WHEN ptown_machine_daily.bb_count IS NOT NULL
                              OR ptown_machine_daily.bb_prob IS NOT NULL THEN 'bb_rb'
                            ELSE excluded.machine_type
                        END,
                        diff_coins = COALESCE(excluded.diff_coins, ptown_machine_daily.diff_coins),
                        weekday = excluded.weekday,
                        dai_tail = excluded.dai_tail,
                        confidence = CASE
                            WHEN ptown_machine_daily.total_g IS NOT NULL THEN ptown_machine_daily.confidence
                            WHEN excluded.estimated_total_g IS NOT NULL OR excluded.toku_count IS NOT NULL
                                THEN excluded.confidence
                            ELSE ptown_machine_daily.confidence
                        END,
                        is_detail_complete = CASE
                            WHEN ptown_machine_daily.total_g IS NOT NULL THEN 1
                            ELSE excluded.is_detail_complete
                        END,
                        scraped_at = CURRENT_TIMESTAMP
                    """,
                    (
                        record.shop_key,
                        record.business_date.isoformat(),
                        record.cd_dai,
                        record.cd_kisyu,
                        record.machine_name,
                        record.bai,
                        record.toku_count,
                        record.toku_ratio,
                        record.toku_max,
                        record.estimated_total_g,
                        record.machine_type,
                        record.diff_coins,
                        derived["weekday"],
                        derived["dai_tail"],
                        derived["confidence"],
                        derived["is_detail_complete"],
                    ),
                )
                saved += 1
        return saved

    def save_detail_records(self, records: list[MachineDetailRecord]) -> int:
        def _save() -> int:
            saved = 0
            with self._connect() as conn:
                for record in records:
                    saved += self._upsert_detail_record(conn, record)
                if records:
                    self._sync_metadata_from_config(conn)
            return saved

        return self._with_db_retry(_save, label="save_detail_records")

    def _upsert_detail_record(self, conn: sqlite3.Connection, record: MachineDetailRecord) -> int:
        derived = compute_derived(
            business_date=record.business_date,
            cd_dai=record.cd_dai,
            total_g=record.total_g,
            machine_type=record.machine_type,
            bb_count=record.bb_count,
            reg_count=record.reg_count,
            bonus_count=record.bonus_count,
        )
        conn.execute(
            """
            INSERT INTO ptown_machine_daily (
                shop_key, date, cd_dai, cd_kisyu, machine_name, bai,
                total_g, bb_count, reg_count, bonus_count,
                diff_coins, bb_prob, reg_prob, combined_prob, final_game,
                max_payout, cd_dai_prev, cd_dai_next, fg_new,
                prev_at_payout_proxy, prev_at_zone_g_proxy, prev_at_ren_proxy,
                prev_prev_at_payout_proxy, prev_prev_at_zone_g_proxy,
                prev_prev_prev_at_payout_proxy, prev_prev_prev_at_zone_g_proxy,
                first_hit_game_proxy, first_cz_hit_game_proxy,
                first_at_hit_game_proxy, first_reg_hit_game_proxy,
                reg_through_count, last_nmk_status,
                prev_at_kakenuke_flag, upper_entry_count_proxy,
                kokuen_absorb_count, is_shortened_proxy,
                final_upper_payout_proxy, cycle_1_reached_proxy, cycle_2_reached_proxy,
                machine_type,
                weekday, dai_tail, confidence, is_detail_complete
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(shop_key, date, cd_dai) DO UPDATE SET
                cd_kisyu = excluded.cd_kisyu,
                machine_name = excluded.machine_name,
                bai = excluded.bai,
                total_g = COALESCE(excluded.total_g, ptown_machine_daily.total_g),
                bb_count = COALESCE(excluded.bb_count, ptown_machine_daily.bb_count),
                reg_count = COALESCE(excluded.reg_count, ptown_machine_daily.reg_count),
                bonus_count = COALESCE(excluded.bonus_count, ptown_machine_daily.bonus_count),
                diff_coins = COALESCE(excluded.diff_coins, ptown_machine_daily.diff_coins),
                bb_prob = COALESCE(excluded.bb_prob, ptown_machine_daily.bb_prob),
                reg_prob = COALESCE(excluded.reg_prob, ptown_machine_daily.reg_prob),
                combined_prob = COALESCE(excluded.combined_prob, ptown_machine_daily.combined_prob),
                final_game = COALESCE(excluded.final_game, ptown_machine_daily.final_game),
                max_payout = COALESCE(excluded.max_payout, ptown_machine_daily.max_payout),
                cd_dai_prev = COALESCE(excluded.cd_dai_prev, ptown_machine_daily.cd_dai_prev),
                cd_dai_next = COALESCE(excluded.cd_dai_next, ptown_machine_daily.cd_dai_next),
                fg_new = COALESCE(excluded.fg_new, ptown_machine_daily.fg_new),
                prev_at_payout_proxy = COALESCE(excluded.prev_at_payout_proxy, ptown_machine_daily.prev_at_payout_proxy),
                prev_at_zone_g_proxy = COALESCE(excluded.prev_at_zone_g_proxy, ptown_machine_daily.prev_at_zone_g_proxy),
                prev_at_ren_proxy = COALESCE(excluded.prev_at_ren_proxy, ptown_machine_daily.prev_at_ren_proxy),
                prev_prev_at_payout_proxy = COALESCE(excluded.prev_prev_at_payout_proxy, ptown_machine_daily.prev_prev_at_payout_proxy),
                prev_prev_at_zone_g_proxy = COALESCE(excluded.prev_prev_at_zone_g_proxy, ptown_machine_daily.prev_prev_at_zone_g_proxy),
                prev_prev_prev_at_payout_proxy = COALESCE(excluded.prev_prev_prev_at_payout_proxy, ptown_machine_daily.prev_prev_prev_at_payout_proxy),
                prev_prev_prev_at_zone_g_proxy = COALESCE(excluded.prev_prev_prev_at_zone_g_proxy, ptown_machine_daily.prev_prev_prev_at_zone_g_proxy),
                first_hit_game_proxy = COALESCE(excluded.first_hit_game_proxy, ptown_machine_daily.first_hit_game_proxy),
                first_cz_hit_game_proxy = COALESCE(excluded.first_cz_hit_game_proxy, ptown_machine_daily.first_cz_hit_game_proxy),
                first_at_hit_game_proxy = COALESCE(excluded.first_at_hit_game_proxy, ptown_machine_daily.first_at_hit_game_proxy),
                first_reg_hit_game_proxy = COALESCE(excluded.first_reg_hit_game_proxy, ptown_machine_daily.first_reg_hit_game_proxy),
                reg_through_count = COALESCE(excluded.reg_through_count, ptown_machine_daily.reg_through_count),
                last_nmk_status = COALESCE(excluded.last_nmk_status, ptown_machine_daily.last_nmk_status),
                prev_at_kakenuke_flag = COALESCE(excluded.prev_at_kakenuke_flag, ptown_machine_daily.prev_at_kakenuke_flag),
                upper_entry_count_proxy = COALESCE(excluded.upper_entry_count_proxy, ptown_machine_daily.upper_entry_count_proxy),
                kokuen_absorb_count = COALESCE(excluded.kokuen_absorb_count, ptown_machine_daily.kokuen_absorb_count),
                is_shortened_proxy = COALESCE(excluded.is_shortened_proxy, ptown_machine_daily.is_shortened_proxy),
                final_upper_payout_proxy = COALESCE(excluded.final_upper_payout_proxy, ptown_machine_daily.final_upper_payout_proxy),
                cycle_1_reached_proxy = COALESCE(excluded.cycle_1_reached_proxy, ptown_machine_daily.cycle_1_reached_proxy),
                cycle_2_reached_proxy = COALESCE(excluded.cycle_2_reached_proxy, ptown_machine_daily.cycle_2_reached_proxy),
                machine_type = excluded.machine_type,
                weekday = excluded.weekday,
                dai_tail = excluded.dai_tail,
                confidence = CASE
                    WHEN excluded.total_g IS NOT NULL THEN excluded.confidence
                    ELSE ptown_machine_daily.confidence
                END,
                is_detail_complete = CASE
                    WHEN excluded.total_g IS NOT NULL THEN excluded.is_detail_complete
                    ELSE ptown_machine_daily.is_detail_complete
                END,
                scraped_at = CURRENT_TIMESTAMP
            """,
            (
                record.shop_key,
                record.business_date.isoformat(),
                record.cd_dai,
                record.cd_kisyu,
                record.machine_name,
                record.bai,
                record.total_g,
                record.bb_count,
                record.reg_count,
                record.bonus_count,
                record.diff_coins,
                record.bb_prob,
                record.reg_prob,
                record.combined_prob,
                record.final_game,
                record.max_payout,
                record.cd_dai_prev,
                record.cd_dai_next,
                record.fg_new,
                record.prev_at_payout_proxy,
                record.prev_at_zone_g_proxy,
                record.prev_at_ren_proxy,
                record.prev_prev_at_payout_proxy,
                record.prev_prev_at_zone_g_proxy,
                getattr(record, "prev_prev_prev_at_payout_proxy", None),
                getattr(record, "prev_prev_prev_at_zone_g_proxy", None),
                record.first_hit_game_proxy,
                record.first_cz_hit_game_proxy,
                record.first_at_hit_game_proxy,
                record.first_reg_hit_game_proxy,
                record.reg_through_count,
                record.last_nmk_status,
                (
                    int(record.prev_at_kakenuke_flag)
                    if record.prev_at_kakenuke_flag is not None
                    else None
                ),
                record.upper_entry_count_proxy,
                record.kokuen_absorb_count,
                (
                    int(record.is_shortened_proxy)
                    if record.is_shortened_proxy is not None
                    else None
                ),
                record.final_upper_payout_proxy,
                (
                    int(record.cycle_1_reached_proxy)
                    if record.cycle_1_reached_proxy is not None
                    else None
                ),
                (
                    int(record.cycle_2_reached_proxy)
                    if record.cycle_2_reached_proxy is not None
                    else None
                ),
                record.machine_type,
                derived["weekday"],
                derived["dai_tail"],
                derived["confidence"],
                derived["is_detail_complete"],
            ),
        )
        return 1

    def load_missing_detail_dai(self, shop_key: str) -> list[str]:
        """詳細が一度も取得できていない台番（total_g が全日 NULL）。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT cd_dai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                GROUP BY cd_dai
                HAVING MAX(CASE WHEN total_g IS NOT NULL THEN 1 ELSE 0 END) = 0
                ORDER BY CAST(cd_dai AS INTEGER) ASC
                """,
                (shop_key,),
            ).fetchall()
        return [str(row["cd_dai"]) for row in rows]

    def _detail_expected_clause(self, prefix: str = "") -> str:
        """一覧に実績があるのに詳細が空の行だけを対象にする。"""
        column = f"{prefix}." if prefix else ""
        return (
            f"{column}total_g IS NULL AND ("
            f"{column}estimated_total_g IS NOT NULL OR "
            f"{column}toku_count IS NOT NULL OR "
            f"{column}toku_ratio IS NOT NULL"
            ")"
        )

    def load_missing_detail_dai_for_date(self, shop_key: str, business_date: str) -> list[str]:
        """指定日の詳細（total_g）が未取得の台番。"""
        clause = self._detail_expected_clause()
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT cd_dai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                  AND date = ?
                  AND {clause}
                ORDER BY CAST(cd_dai AS INTEGER) ASC
                """,
                (shop_key, business_date),
            ).fetchall()
        return [str(row["cd_dai"]) for row in rows]

    def load_incomplete_detail_dai_for_dates(
        self,
        shop_key: str,
        dates: list[str],
        table_numbers: list[str] | None = None,
    ) -> list[str]:
        """指定日のいずれかで total_g が無い台番（一覧行が無い日も含む）。"""
        dates = [str(d) for d in dates if d]
        if not dates:
            return []
        with self._connect() as conn:
            if table_numbers:
                known = [str(d) for d in table_numbers if str(d).strip()]
            else:
                known = [
                    str(row["cd_dai"])
                    for row in conn.execute(
                        """
                        SELECT DISTINCT cd_dai
                        FROM ptown_machine_daily
                        WHERE shop_key = ?
                        ORDER BY CAST(cd_dai AS INTEGER) ASC
                        """,
                        (shop_key,),
                    ).fetchall()
                ]
            if not known:
                return []
            complete: set[str] = set()
            date_placeholders = ",".join("?" for _ in dates)
            dai_placeholders = ",".join("?" for _ in known)
            rows = conn.execute(
                f"""
                SELECT cd_dai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                  AND date IN ({date_placeholders})
                  AND cd_dai IN ({dai_placeholders})
                  AND total_g IS NOT NULL
                GROUP BY cd_dai
                HAVING COUNT(DISTINCT date) = ?
                """,
                (shop_key, *dates, *known, len(dates)),
            ).fetchall()
            complete = {str(row["cd_dai"]) for row in rows}
        return [dai for dai in known if dai not in complete]

    def load_hist_proxy_fill_stats(
        self,
        shop_key: str,
        day_count: int = 14,
    ) -> dict[str, int]:
        """直近N日の detail 行に対する Hist proxy 充足率。"""
        day_count = max(1, day_count)
        with self._connect() as conn:
            row = conn.execute(
                """
                WITH recent_dates AS (
                    SELECT DISTINCT date
                    FROM ptown_machine_daily
                    WHERE shop_key = ?
                    ORDER BY date DESC
                    LIMIT ?
                )
                SELECT
                    COUNT(*) AS detail_rows,
                    SUM(CASE WHEN first_hit_game_proxy IS NOT NULL THEN 1 ELSE 0 END) AS any_hit,
                    SUM(CASE WHEN first_cz_hit_game_proxy IS NOT NULL THEN 1 ELSE 0 END) AS cz_hit,
                    SUM(CASE WHEN first_at_hit_game_proxy IS NOT NULL THEN 1 ELSE 0 END) AS at_hit,
                    SUM(CASE WHEN first_reg_hit_game_proxy IS NOT NULL THEN 1 ELSE 0 END) AS reg_hit
                FROM ptown_machine_daily p
                INNER JOIN recent_dates r ON p.date = r.date
                WHERE p.shop_key = ?
                  AND p.total_g IS NOT NULL
                """,
                (shop_key, day_count, shop_key),
            ).fetchone()
        if row is None:
            return {
                "detail_rows": 0,
                "any_hit": 0,
                "cz_hit": 0,
                "at_hit": 0,
                "reg_hit": 0,
            }
        return {
            "detail_rows": int(row["detail_rows"] or 0),
            "any_hit": int(row["any_hit"] or 0),
            "cz_hit": int(row["cz_hit"] or 0),
            "at_hit": int(row["at_hit"] or 0),
            "reg_hit": int(row["reg_hit"] or 0),
        }

    def load_stale_hist_proxy_dai(
        self,
        shop_key: str,
        day_count: int = 8,
        limit: int = 40,
    ) -> list[str]:
        """detail 取得済みだが Hist proxy が全欠落の台（再取得優先）。"""
        day_count = max(1, day_count)
        limit = max(1, limit)
        with self._connect() as conn:
            rows = conn.execute(
                """
                WITH recent_dates AS (
                    SELECT DISTINCT date
                    FROM ptown_machine_daily
                    WHERE shop_key = ?
                    ORDER BY date DESC
                    LIMIT ?
                )
                SELECT DISTINCT p.cd_dai
                FROM ptown_machine_daily p
                INNER JOIN recent_dates r ON p.date = r.date
                WHERE p.shop_key = ?
                  AND p.total_g IS NOT NULL
                  AND p.first_hit_game_proxy IS NULL
                  AND p.first_cz_hit_game_proxy IS NULL
                  AND p.first_at_hit_game_proxy IS NULL
                  AND p.first_reg_hit_game_proxy IS NULL
                ORDER BY CAST(p.cd_dai AS INTEGER) ASC
                LIMIT ?
                """,
                (shop_key, day_count, shop_key, limit),
            ).fetchall()
        return [str(row["cd_dai"]) for row in rows]

    def rank_shops_for_hist_proxy_backfill(
        self,
        shop_keys: list[str],
        day_count: int = 14,
    ) -> list[tuple[str, dict[str, int]]]:
        """CZ/AT proxy が薄い店を優先度順に返す。"""
        ranked: list[tuple[str, dict[str, int], float]] = []
        for shop_key in shop_keys:
            stats = self.load_hist_proxy_fill_stats(shop_key, day_count)
            detail = stats["detail_rows"]
            if detail <= 0:
                continue
            combined = stats["cz_hit"] + stats["at_hit"]
            gap_pct = 100.0 * (1.0 - combined / (detail * 2))
            ranked.append((shop_key, stats, gap_pct))
        ranked.sort(key=lambda x: (-x[2], -x[1]["detail_rows"]))
        return [(shop, stats) for shop, stats, _ in ranked]

    def load_missing_detail_dai_for_recent_days(
        self,
        shop_key: str,
        day_count: int = 8,
    ) -> list[str]:
        """直近N営業日のいずれかで詳細（total_g）が未取得の台番。"""
        day_count = max(1, day_count)
        clause = self._detail_expected_clause("p")
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                WITH recent_dates AS (
                    SELECT DISTINCT date
                    FROM ptown_machine_daily
                    WHERE shop_key = ?
                    ORDER BY date DESC
                    LIMIT ?
                )
                SELECT DISTINCT p.cd_dai
                FROM ptown_machine_daily p
                INNER JOIN recent_dates r ON p.date = r.date
                WHERE p.shop_key = ?
                  AND {clause}
                ORDER BY CAST(p.cd_dai AS INTEGER) ASC
                """,
                (shop_key, day_count, shop_key),
            ).fetchall()
        return [str(row["cd_dai"]) for row in rows]

    def load_machine_models_from_db(self, shop_key: str) -> list[MachineModel]:
        """直近の台別データから機種一覧を復元する（API失敗時のフォールバック）。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT machine_name, cd_kisyu, bai
                FROM ptown_machine_daily
                WHERE shop_key = ?
                GROUP BY machine_name, cd_kisyu, bai
                ORDER BY machine_name ASC
                """,
                (shop_key,),
            ).fetchall()
        return [
            MachineModel(
                machine_name=str(row["machine_name"]),
                cd_kisyu=str(row["cd_kisyu"]),
                bai=float(row["bai"]),
                table_numbers=(),
            )
            for row in rows
        ]

    def sync_islands_from_machine_models(
        self,
        shop_key: str,
        models: list[MachineModel],
    ) -> int:
        mappings = build_island_mappings(models)
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM dai_island WHERE shop_key = ? AND note LIKE ?",
                (shop_key, f"{M03_AUTO_NOTE}%"),
            )
            for mapping in mappings:
                existing = conn.execute(
                    """
                    SELECT note FROM dai_island
                    WHERE shop_key = ? AND cd_dai = ?
                    """,
                    (shop_key, mapping.cd_dai),
                ).fetchone()
                if existing is not None and not str(existing["note"]).startswith(M03_AUTO_NOTE):
                    continue
                conn.execute(
                    """
                    INSERT INTO dai_island (shop_key, cd_dai, island_id, note)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(shop_key, cd_dai) DO UPDATE SET
                        island_id = excluded.island_id,
                        note = excluded.note
                    """,
                    (shop_key, mapping.cd_dai, mapping.island_id, mapping.note),
                )
            self._apply_island_ids(conn, shop_key)
        return len(mappings)

    def _apply_island_ids(self, conn: sqlite3.Connection, shop_key: str) -> None:
        conn.execute(
            """
            UPDATE ptown_machine_daily
            SET island_id = (
                SELECT island_id FROM dai_island
                WHERE dai_island.shop_key = ptown_machine_daily.shop_key
                  AND dai_island.cd_dai = ptown_machine_daily.cd_dai
            )
            WHERE shop_key = ?
              AND EXISTS (
                SELECT 1 FROM dai_island
                WHERE dai_island.shop_key = ptown_machine_daily.shop_key
                  AND dai_island.cd_dai = ptown_machine_daily.cd_dai
              )
            """,
            (shop_key,),
        )

    def refresh_derived_fields(self, shop_key: str | None = None) -> int:
        with self._connect() as conn:
            if shop_key is None:
                self._backfill_derived_fields(conn)
                self._backfill_first_data_dates(conn)
            else:
                rows = conn.execute(
                    """
                    SELECT shop_key, date, cd_dai, total_g, machine_type,
                           bb_count, reg_count, bonus_count, toku_count
                    FROM ptown_machine_daily
                    WHERE shop_key = ?
                    """,
                    (shop_key,),
                ).fetchall()
                for row in rows:
                    derived = compute_derived(
                        business_date=row["date"],
                        cd_dai=row["cd_dai"],
                        total_g=row["total_g"],
                        machine_type=row["machine_type"],
                        bb_count=row["bb_count"],
                        reg_count=row["reg_count"],
                        bonus_count=row["bonus_count"],
                        toku_count=row["toku_count"],
                    )
                    conn.execute(
                        """
                        UPDATE ptown_machine_daily
                        SET weekday = ?, dai_tail = ?, confidence = ?, confidence_reason = ?,
                            is_detail_complete = ?
                        WHERE shop_key = ? AND date = ? AND cd_dai = ?
                        """,
                        (
                            derived["weekday"],
                            derived["dai_tail"],
                            derived["confidence"],
                            derived["confidence_reason"],
                            derived["is_detail_complete"],
                            row["shop_key"],
                            row["date"],
                            row["cd_dai"],
                        ),
                    )
                self._backfill_first_data_dates(conn, shop_key)
            count = conn.execute("SELECT COUNT(*) FROM ptown_machine_daily").fetchone()[0]
        return int(count)

    def refresh_papimo_computed_fields(self, shop_key: str) -> int:
        specs = load_machine_specs()
        updated = 0
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu, machine_name, machine_type,
                       toku_count, bonus_count, total_g,
                       bb_count, reg_count, bb_prob, reg_prob, combined_prob
                FROM ptown_machine_daily
                WHERE shop_key = ? AND total_g IS NOT NULL
                """,
                (shop_key,),
            ).fetchall()
            for row in rows:
                fields = compute_papimo_fields(
                    machine_name=row["machine_name"],
                    papimo_cd_kisyu=row["cd_kisyu"],
                    machine_type=row["machine_type"],
                    toku_count=row["toku_count"],
                    bonus_count=row["bonus_count"],
                    total_g=row["total_g"],
                    specs=specs,
                )
                prob_fields = compute_prob_fields(
                    machine_type=fields["machine_type"],
                    total_g=row["total_g"],
                    bb_count=row["bb_count"],
                    reg_count=row["reg_count"],
                    bonus_count=row["bonus_count"],
                    bb_prob=row["bb_prob"],
                    reg_prob=row["reg_prob"],
                    combined_prob=row["combined_prob"],
                )
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET toku_max = ?,
                        estimated_total_g = ?,
                        toku_ratio = ?,
                        machine_type = ?,
                        bb_prob = COALESCE(bb_prob, ?),
                        reg_prob = COALESCE(reg_prob, ?),
                        combined_prob = COALESCE(combined_prob, ?)
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (
                        fields["toku_max"],
                        fields["estimated_total_g"],
                        fields["toku_ratio"],
                        fields["machine_type"],
                        prob_fields["bb_prob"],
                        prob_fields["reg_prob"],
                        prob_fields["combined_prob"],
                        row["shop_key"],
                        row["date"],
                        row["cd_dai"],
                    ),
                )
                updated += 1
        return updated

    def load_missing_slump_diff_rows(
        self,
        shop_key: str,
        *,
        min_date: str,
    ) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu
                FROM ptown_machine_daily
                WHERE shop_key = ?
                  AND total_g IS NOT NULL
                  AND diff_coins IS NULL
                  AND date >= ?
                ORDER BY date DESC, CAST(cd_dai AS INTEGER)
                """,
                (shop_key, min_date),
            ).fetchall()
        return [dict(row) for row in rows]

    def load_slump_diff_rows(
        self,
        shop_key: str,
        *,
        min_date: str,
    ) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu
                FROM ptown_machine_daily
                WHERE shop_key = ? AND total_g IS NOT NULL AND date >= ?
                ORDER BY date DESC, CAST(cd_dai AS INTEGER)
                """,
                (shop_key, min_date),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_diff_coins(
        self,
        *,
        shop_key: str,
        business_date: str,
        cd_dai: str,
        diff_coins: int,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ptown_machine_daily
                SET diff_coins = ?
                WHERE shop_key = ? AND date = ? AND cd_dai = ?
                """,
                (diff_coins, shop_key, business_date, cd_dai),
            )

    def refresh_setting_scores(self, shop_key: str) -> int:
        specs = load_machine_specs()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu, machine_name, machine_type, confidence, total_g,
                       bb_prob, reg_prob, combined_prob, toku_ratio, diff_coins
                FROM ptown_machine_daily
                WHERE shop_key = ?
                ORDER BY date, CAST(cd_dai AS INTEGER)
                """,
                (shop_key,),
            ).fetchall()
            if not rows:
                return 0

            row_dicts = [dict(row) for row in rows]
            scores = compute_setting_scores(row_dicts, specs)
            for row, score in zip(rows, scores, strict=True):
                filters = compute_score_filters(
                    setting_score=score.setting_score,
                    diff_coins=row["diff_coins"],
                )
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET setting_score = ?,
                        estimated_setting = ?,
                        setting_rank_pct = ?,
                        setting_score_method = ?,
                        setting_score_reason = ?,
                        high_setting_score = ?,
                        positive_diff = ?,
                        score_diff_match = ?
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (
                        score.setting_score,
                        score.estimated_setting,
                        score.setting_rank_pct,
                        score.setting_score_method,
                        score.setting_score_reason,
                        filters["high_setting_score"],
                        filters["positive_diff"],
                        filters["score_diff_match"],
                        row["shop_key"],
                        row["date"],
                        row["cd_dai"],
                    ),
                )
        return len(rows)

    def save_ptown_visit_events(self, events: list[PtownVisitEvent]) -> int:
        if not events:
            return 0
        shop_key = events[0].shop_key
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM ptown_visit_event WHERE shop_key = ?",
                (shop_key,),
            )
            for event in events:
                conn.execute(
                    """
                    INSERT INTO ptown_visit_event (
                        shop_key, date, event_title, visitor_name, visitor_key,
                        event_type, time_range, source, is_pr, announced_date, note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.shop_key,
                        event.business_date.isoformat(),
                        event.event_title,
                        event.visitor_name,
                        event.visitor_key,
                        event.event_type,
                        event.time_range,
                        event.source,
                        int(event.is_pr),
                        event.announced_date.isoformat() if event.announced_date else None,
                        event.note,
                    ),
                )
            conn.execute(
                "DELETE FROM shop_event_tag WHERE shop_key = ? AND note LIKE ?",
                (shop_key, f"{PTOWN_AUTO_NOTE_PREFIX}%"),
            )
            for event in events:
                note = f"{PTOWN_AUTO_NOTE_PREFIX}{event.event_title}"
                for tag in build_event_tags(event):
                    conn.execute(
                        """
                        INSERT INTO shop_event_tag (shop_key, date, tag, note)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(shop_key, date, tag) DO UPDATE SET note = excluded.note
                        """,
                        (shop_key, event.business_date.isoformat(), tag, note),
                    )
        return len(events)

    def list_ptown_visit_events(
        self,
        shop_key: str,
        *,
        business_date: date | None = None,
    ) -> list[dict[str, Any]]:
        """ぱちタウン最新情報（来店・取材等）を返す."""
        with self._connect() as conn:
            if business_date is None:
                rows = conn.execute(
                    """
                    SELECT shop_key, date, event_title, visitor_name, visitor_key,
                           event_type, time_range, source, is_pr, announced_date, note
                    FROM ptown_visit_event
                    WHERE shop_key = ?
                    ORDER BY date ASC, event_title ASC
                    """,
                    (shop_key,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT shop_key, date, event_title, visitor_name, visitor_key,
                           event_type, time_range, source, is_pr, announced_date, note
                    FROM ptown_visit_event
                    WHERE shop_key = ? AND date = ?
                    ORDER BY event_title ASC
                    """,
                    (shop_key, business_date.isoformat()),
                ).fetchall()
        return [dict(row) for row in rows]

    def refresh_birthday_tags(self, shop_key: str) -> int:
        definitions = [
            definition
            for definition in load_birthday_definitions()
            if definition.shop_key == shop_key
        ]
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM shop_event_tag WHERE shop_key = ? AND note LIKE ?",
                (shop_key, f"{BIRTHDAY_AUTO_NOTE_PREFIX}%"),
            )
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu, machine_name
                FROM ptown_machine_daily
                WHERE shop_key = ?
                """,
                (shop_key,),
            ).fetchall()

            date_tags: dict[str, set[tuple[str, str]]] = {}
            for row in rows:
                matches = find_birthday_matches(
                    business_date=row["date"],
                    machine_name=row["machine_name"],
                    cd_kisyu=row["cd_kisyu"],
                    definitions=definitions,
                )
                label = None
                if matches:
                    label = birthday_label(matches)
                    for definition in matches:
                        for tag in build_birthday_tags(definition):
                            date_tags.setdefault(row["date"], set()).add(
                                (tag, definition.note or definition.character)
                            )
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET birthday_match = ?, birthday_label = ?
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (1 if matches else 0, label, row["shop_key"], row["date"], row["cd_dai"]),
                )

            for business_date, tag_set in date_tags.items():
                for tag, note in tag_set:
                    conn.execute(
                        """
                        INSERT INTO shop_event_tag (shop_key, date, tag, note)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(shop_key, date, tag) DO UPDATE SET note = excluded.note
                        """,
                        (shop_key, business_date, tag, f"{BIRTHDAY_AUTO_NOTE_PREFIX}{note}"),
                    )

            conn.execute(
                """
                UPDATE ptown_machine_daily
                SET event_tags = (
                    SELECT GROUP_CONCAT(tag, ',')
                    FROM shop_event_tag e
                    WHERE e.shop_key = ptown_machine_daily.shop_key
                      AND e.date = ptown_machine_daily.date
                )
                WHERE shop_key = ?
                """,
                (shop_key,),
            )
        return len(rows)

    def refresh_minrepo_tags(self, shop_key: str) -> int:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ptown_machine_daily
                SET shop_is_event_day = COALESCE((
                    SELECT m.is_event_day
                    FROM minrepo_daily m
                    WHERE m.shop_key = ptown_machine_daily.shop_key
                      AND m.date = ptown_machine_daily.date
                ), 0),
                event_tags = (
                    SELECT GROUP_CONCAT(tag, ',')
                    FROM shop_event_tag e
                    WHERE e.shop_key = ptown_machine_daily.shop_key
                      AND e.date = ptown_machine_daily.date
                ),
                ptown_visit_day = COALESCE((
                    SELECT 1
                    FROM ptown_visit_event v
                    WHERE v.shop_key = ptown_machine_daily.shop_key
                      AND v.date = ptown_machine_daily.date
                    LIMIT 1
                ), 0),
                ptown_visitor = (
                    SELECT GROUP_CONCAT(DISTINCT visitor_name)
                    FROM ptown_visit_event v
                    WHERE v.shop_key = ptown_machine_daily.shop_key
                      AND v.date = ptown_machine_daily.date
                      AND v.visitor_name IS NOT NULL
                      AND v.visitor_name != ''
                ),
                ptown_event_titles = (
                    SELECT GROUP_CONCAT(event_title, ' | ')
                    FROM ptown_visit_event v
                    WHERE v.shop_key = ptown_machine_daily.shop_key
                      AND v.date = ptown_machine_daily.date
                ),
                ptown_event_type = (
                    SELECT event_type
                    FROM ptown_visit_event v
                    WHERE v.shop_key = ptown_machine_daily.shop_key
                      AND v.date = ptown_machine_daily.date
                    ORDER BY CASE v.event_type
                        WHEN 'visitor' THEN 1 WHEN 'syuzai' THEN 2 WHEN 'award' THEN 3 ELSE 4 END
                    LIMIT 1
                )
                WHERE shop_key = ?
                """,
                (shop_key,),
            )

            highlights_by_date: dict[str, list[tuple[str, str]]] = {}
            for row in conn.execute(
                """
                SELECT date, rating, machine_name
                FROM minrepo_machine_highlight
                WHERE shop_key = ?
                """,
                (shop_key,),
            ):
                highlights_by_date.setdefault(row["date"], []).append(
                    (row["rating"], row["machine_name"])
                )

            tail_digits_by_date: dict[str, set[int]] = {}
            for row in conn.execute(
                """
                SELECT date, tail_digit
                FROM minrepo_tail_highlight
                WHERE shop_key = ?
                """,
                (shop_key,),
            ):
                tail_digits_by_date.setdefault(row["date"], set()).add(int(row["tail_digit"]))

            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, machine_name, dai_tail
                FROM ptown_machine_daily
                WHERE shop_key = ?
                """,
                (shop_key,),
            ).fetchall()

            for row in rows:
                highlights = highlights_by_date.get(row["date"], [])
                rating = (
                    find_minrepo_rating(row["machine_name"], highlights)
                    if highlights
                    else None
                )
                tail_digits = tail_digits_by_date.get(row["date"], set())
                tail_match = 1 if int(row["dai_tail"]) in tail_digits else 0
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET minrepo_machine_rating = ?,
                        minrepo_tail_match = ?,
                        is_minrepo_highlight = ?
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (
                        rating,
                        tail_match,
                        1 if rating else 0,
                        row["shop_key"],
                        row["date"],
                        row["cd_dai"],
                    ),
                )

            count = conn.execute(
                "SELECT COUNT(*) FROM ptown_machine_daily WHERE shop_key = ?",
                (shop_key,),
            ).fetchone()[0]
        return int(count)

    def refresh_strong_pick(self, shop_key: str) -> int:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT shop_key, date, cd_dai, score_diff_match,
                       minrepo_machine_rating, minrepo_tail_match
                FROM ptown_machine_daily
                WHERE shop_key = ?
                """,
                (shop_key,),
            ).fetchall()
            for row in rows:
                strong_pick = compute_strong_pick(
                    score_diff_match=int(row["score_diff_match"] or 0),
                    minrepo_machine_rating=row["minrepo_machine_rating"],
                    minrepo_tail_match=row["minrepo_tail_match"],
                )
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET strong_pick = ?
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (strong_pick, row["shop_key"], row["date"], row["cd_dai"]),
                )
        return len(rows)

    def refresh_reset_judgments(self, shop_key: str) -> int:
        """台日ごとにリセ/据え判定を計算して DB に保存する（傾向分析用）。"""
        from datetime import datetime

        from slot_analyzer.hyena_reset import annotate_reset_columns

        with self._connect() as conn:
            df = pd.read_sql_query(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu, machine_name,
                       total_g, final_game, fg_new, days_since_first, install_date,
                       first_hit_game_proxy, first_cz_hit_game_proxy,
                       first_at_hit_game_proxy, first_reg_hit_game_proxy
                FROM ptown_machine_daily
                WHERE shop_key = ?
                ORDER BY date ASC, CAST(cd_dai AS INTEGER) ASC
                """,
                conn,
                params=(shop_key,),
            )
            if df.empty:
                return 0
            annotated = annotate_reset_columns(df)
            judged_at = datetime.now().replace(microsecond=0).isoformat(timespec="seconds")
            updated = 0
            for row in annotated.itertuples(index=False):
                conn.execute(
                    """
                    UPDATE ptown_machine_daily
                    SET is_reset = ?,
                        reset_confidence = ?,
                        reset_reasons = ?,
                        reset_rule_id = ?,
                        reset_judged_at = ?
                    WHERE shop_key = ? AND date = ? AND cd_dai = ?
                    """,
                    (
                        int(getattr(row, "is_reset", 0) or 0),
                        str(getattr(row, "reset_confidence", None) or "none"),
                        str(getattr(row, "reset_reasons", None) or ""),
                        str(getattr(row, "reset_rule_id", None) or ""),
                        judged_at,
                        str(getattr(row, "shop_key")),
                        str(getattr(row, "date")),
                        str(getattr(row, "cd_dai")),
                    ),
                )
                updated += 1
        return updated

    def load_machine_daily_dataframe(self, shop_key: str) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                """
                SELECT shop_key, date, cd_dai, cd_kisyu, machine_name, bai,
                       toku_count, toku_ratio, toku_max, estimated_total_g,
                       total_g, bb_count, reg_count, bonus_count,
                       diff_coins, bb_prob, reg_prob, combined_prob, final_game,
                       max_payout, cd_dai_prev, cd_dai_next, fg_new,
                       machine_type, weekday, dai_tail, confidence, confidence_reason,
                       is_detail_complete,
                       island_id, install_date, first_data_date, days_since_first,
                       setting_score, estimated_setting, setting_rank_pct,
                       setting_score_method, setting_score_reason,
                       high_setting_score, positive_diff, score_diff_match,
                       minrepo_machine_rating, minrepo_tail_match, shop_is_event_day,
                       event_tags, is_minrepo_highlight, strong_pick,
                       ptown_visit_day, ptown_visitor, ptown_event_titles, ptown_event_type,
                       birthday_match, birthday_label, scraped_at,
                       is_reset, reset_confidence, reset_reasons, reset_rule_id, reset_judged_at
                FROM ptown_machine_daily
                WHERE shop_key = ?
                ORDER BY date DESC, CAST(cd_dai AS INTEGER) ASC
                """,
                conn,
                params=(shop_key,),
            )

    def load_enriched_machine_daily_dataframe(self, shop_key: str) -> pd.DataFrame:
        with self._connect() as conn:
            df = pd.read_sql_query(
                """
                SELECT
                    p.*,
                    m.total_diff AS shop_total_diff,
                    m.avg_diff AS shop_avg_diff,
                    m.avg_g AS shop_avg_g,
                    m.highlights_raw AS shop_highlights_raw
                FROM ptown_machine_daily p
                LEFT JOIN minrepo_daily m
                  ON m.shop_key = p.shop_key AND m.date = p.date
                WHERE p.shop_key = ?
                ORDER BY p.date DESC, CAST(p.cd_dai AS INTEGER) ASC
                """,
                conn,
                params=(shop_key,),
            )
        return df

    def export_machine_daily_csv(self, shop_key: str, csv_path: Path) -> Path:
        df = self.load_machine_daily_dataframe(shop_key)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        return csv_path

    def export_enriched_machine_daily_csv(self, shop_key: str, csv_path: Path) -> Path:
        df = self.load_enriched_machine_daily_dataframe(shop_key)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        return csv_path

    def load_daily_dataframe(self, shop_key: str) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                """
                SELECT shop_key, date, date_label, weekday, detail_url,
                       total_diff, avg_diff, avg_g, highlights_raw, is_event_day, scraped_at
                FROM minrepo_daily
                WHERE shop_key = ?
                ORDER BY date DESC
                """,
                conn,
                params=(shop_key,),
            )

    def export_daily_csv(self, shop_key: str, csv_path: Path) -> Path:
        df = self.load_daily_dataframe(shop_key)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        return csv_path
