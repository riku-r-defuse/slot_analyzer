from __future__ import annotations

import sqlite3
from pathlib import Path

from slot_analyzer.storage.sqlite_store import SqliteStore


def test_load_missing_detail_dai_for_recent_days() -> None:
    db_path = Path("test_recent_missing.db")
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE ptown_machine_daily (
            shop_key TEXT NOT NULL,
            date TEXT NOT NULL,
            cd_dai TEXT NOT NULL,
            total_g INTEGER,
            toku_count INTEGER,
            toku_ratio REAL,
            estimated_total_g INTEGER
        );
        INSERT INTO ptown_machine_daily VALUES
          ('shop', '2026-07-10', '0601', 1000, 10, 100.0, 1000),
          ('shop', '2026-07-11', '0601', 2000, 10, 100.0, 2000),
          ('shop', '2026-07-12', '0601', NULL, 10, 100.0, 1500),
          ('shop', '2026-07-12', '0602', NULL, 5, 80.0, 800),
          ('shop', '2026-07-05', '0603', NULL, NULL, NULL, NULL),
          ('shop', '2026-07-12', '0603', NULL, NULL, NULL, NULL);
        """
    )
    conn.close()
    # SqliteStore expects full schema; use minimal wrapper by patching only what we need.
    store = SqliteStore.__new__(SqliteStore)
    store._db_path = db_path

    assert store.load_missing_detail_dai_for_date("shop", "2026-07-12") == [
        "0601",
        "0602",
    ]
    assert store.load_missing_detail_dai_for_recent_days("shop", 2) == [
        "0601",
        "0602",
    ]
    # skip-today 相当: 今日(12)が空でも、昨日以前が埋まっている台は対象外
    assert store.load_incomplete_detail_dai_for_dates(
        "shop",
        ["2026-07-10", "2026-07-11"],
        table_numbers=["0601", "0602", "0603"],
    ) == ["0602", "0603"]
    assert store.load_incomplete_detail_dai_for_dates(
        "shop",
        ["2026-07-11", "2026-07-12"],
        table_numbers=["0601", "0602", "0603"],
    ) == ["0601", "0602", "0603"]

    if db_path.exists():
        try:
            db_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    test_load_missing_detail_dai_for_recent_days()
    print("ok")
