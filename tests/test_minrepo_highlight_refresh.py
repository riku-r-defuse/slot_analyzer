from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from slot_analyzer.storage.sqlite_store import SqliteStore


def _test_store(tmp_path: Path) -> SqliteStore:
    db_path = tmp_path / "test.db"
    store = SqliteStore(db_path)
    with store._connect() as conn:
        conn.execute(
            """
            INSERT INTO minrepo_daily (
                shop_key, date, date_label, weekday, detail_url,
                total_diff, avg_diff, avg_g, highlights_raw, is_event_day
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "shop",
                "2026-06-23",
                "6/23(火)",
                "火",
                "https://example.com/1",
                44240,
                158,
                3037,
                "▲真打 吉宗▲末尾2",
                0,
            ),
        )
    return store


def test_refresh_minrepo_highlight_tables_reparses_tails(tmp_path: Path) -> None:
    store = _test_store(tmp_path)
    machines, tails = store.refresh_minrepo_highlight_tables("shop")
    assert machines == 1
    assert tails == 1
