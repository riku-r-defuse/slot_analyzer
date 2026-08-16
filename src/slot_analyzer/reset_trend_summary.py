"""店×曜日のリセ/据え傾向サマリー（100%不要・探索用）.

is_reset は medium 以上の確定ライン。
reset_hint_rate は reset_confidence != none（low 含む）の割合。
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from slot_analyzer.config import PROJECT_ROOT, load_config
from slot_analyzer.derived_fields import WEEKDAYS

REPORT_DIR = PROJECT_ROOT / "data" / "reports"
TZ = ZoneInfo("Asia/Tokyo")


@dataclass
class ShopTrendRow:
    shop_key: str
    total: int = 0
    hint: int = 0
    reset: int = 0
    low: int = 0
    medium: int = 0
    high: int = 0
    by_weekday: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def hint_rate_pct(self) -> float | None:
        if self.total <= 0:
            return None
        return round(100.0 * self.hint / self.total, 1)

    @property
    def reset_rate_pct(self) -> float | None:
        if self.total <= 0:
            return None
        return round(100.0 * self.reset / self.total, 1)


def _empty_weekday() -> dict[str, int]:
    return {"total": 0, "hint": 0, "reset": 0}


def load_reset_trend_rows(
    *,
    start: date,
    end: date,
    shop_keys: list[str] | None = None,
) -> list[sqlite3.Row]:
    cfg = load_config()
    conn = sqlite3.connect(cfg.storage.sqlite_path)
    conn.row_factory = sqlite3.Row
    clauses = ["date >= ?", "date <= ?"]
    params: list[Any] = [start.isoformat(), end.isoformat()]
    if shop_keys:
        placeholders = ",".join("?" for _ in shop_keys)
        clauses.append(f"shop_key IN ({placeholders})")
        params.extend(shop_keys)
    sql = f"""
        SELECT shop_key, date, weekday,
               is_reset, reset_confidence
        FROM ptown_machine_daily
        WHERE {' AND '.join(clauses)}
        ORDER BY shop_key, date
    """
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return list(rows)


def build_shop_trends(rows: list[sqlite3.Row]) -> list[ShopTrendRow]:
    by_shop: dict[str, ShopTrendRow] = {}
    for row in rows:
        shop = str(row["shop_key"])
        trend = by_shop.setdefault(shop, ShopTrendRow(shop_key=shop))
        conf = str(row["reset_confidence"] or "none")
        weekday = str(row["weekday"] or "").strip()
        if weekday not in WEEKDAYS:
            weekday = "?"
        wd = trend.by_weekday.setdefault(weekday, _empty_weekday())

        trend.total += 1
        wd["total"] += 1
        if int(row["is_reset"] or 0) > 0:
            trend.reset += 1
            wd["reset"] += 1
        if conf != "none":
            trend.hint += 1
            wd["hint"] += 1
        if conf == "low":
            trend.low += 1
        elif conf == "medium":
            trend.medium += 1
        elif conf == "high":
            trend.high += 1
    return sorted(by_shop.values(), key=lambda x: x.shop_key)


def format_trend_summary_markdown(
    trends: list[ShopTrendRow],
    *,
    start: date,
    end: date,
    total_rows: int,
) -> str:
    lines = [
        "# リセ/据え 傾向サマリー（探索用）",
        "",
        f"- 生成: {datetime.now(TZ).strftime('%Y-%m-%d %H:%M JST')}",
        f"- 期間: {start.isoformat()} 〜 {end.isoformat()}",
        f"- 台日: {total_rows}",
        "",
        "## 読み方",
        "",
        "- **hint率** … `reset_confidence` が low/medium/high（100%不要の探索用）",
        "- **reset率** … `is_reset=1`（medium以上の確定ライン）",
        "- ハイエナ通知とは別。店癖・設定研究の材料",
        "",
        "## 店別",
        "",
        "| 店 | 台日 | hint率 | reset率 | low | med | high |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for t in trends:
        hint = "-" if t.hint_rate_pct is None else f"{t.hint_rate_pct}%"
        reset = "-" if t.reset_rate_pct is None else f"{t.reset_rate_pct}%"
        lines.append(
            f"| {t.shop_key} | {t.total} | {hint} | {reset} | "
            f"{t.low} | {t.medium} | {t.high} |"
        )

    for t in trends:
        if t.total <= 0:
            continue
        lines.extend(["", f"## {t.shop_key} × 曜日", ""])
        lines.append("| 曜 | 台日 | hint率 | reset率 |")
        lines.append("|---|---:|---:|---:|")
        for wd in WEEKDAYS:
            stats = t.by_weekday.get(wd)
            if not stats or stats["total"] <= 0:
                continue
            hint_pct = round(100.0 * stats["hint"] / stats["total"], 1)
            reset_pct = round(100.0 * stats["reset"] / stats["total"], 1)
            lines.append(
                f"| {wd} | {stats['total']} | {hint_pct}% | {reset_pct}% |"
            )
        unknown = t.by_weekday.get("?")
        if unknown and unknown["total"] > 0:
            hint_pct = round(100.0 * unknown["hint"] / unknown["total"], 1)
            reset_pct = round(100.0 * unknown["reset"] / unknown["total"], 1)
            lines.append(
                f"| ? | {unknown['total']} | {hint_pct}% | {reset_pct}% |"
            )

    lines.append("")
    return "\n".join(lines)


def write_trend_summary(markdown: str, *, stamp: str | None = None) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(TZ).strftime("%Y%m%dT%H%M%S")
    stamped = REPORT_DIR / f"reset_trend_summary_{stamp}.md"
    latest = REPORT_DIR / "reset_trend_summary_latest.md"
    stamped.write_text(markdown, encoding="utf-8")
    latest.write_text(markdown, encoding="utf-8")
    return stamped, latest


def run_trend_summary(
    *,
    days: int = 28,
    start: date | None = None,
    end: date | None = None,
    shop_keys: list[str] | None = None,
) -> tuple[str, Path, Path]:
    end = end or (date.today() - timedelta(days=1))
    start = start or (end - timedelta(days=max(1, days - 1)))
    rows = load_reset_trend_rows(start=start, end=end, shop_keys=shop_keys)
    trends = build_shop_trends(rows)
    md = format_trend_summary_markdown(
        trends, start=start, end=end, total_rows=len(rows)
    )
    paths = write_trend_summary(md)
    return md, paths[0], paths[1]
