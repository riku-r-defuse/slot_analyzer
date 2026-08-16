from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from analyze_factors import (  # noqa: E402
    append_confidence_high_sections,
    append_minrepo_rating_sections,
    append_shop_mood_sections,
    minrepo_rating_label,
    order_rating_summary,
    shop_mood_label,
)


def test_minrepo_rating_label() -> None:
    assert minrepo_rating_label("◎") == "◎"
    assert minrepo_rating_label(None) == "なし"
    assert minrepo_rating_label("") == "なし"


def test_order_rating_summary() -> None:
    summary = pd.DataFrame(
        {"件数": [10, 5, 3, 1]},
        index=["なし", "▲", "◎", "☆"],
    )
    ordered = order_rating_summary(summary)
    assert list(ordered.index) == ["☆", "◎", "▲", "なし"]


def test_append_minrepo_rating_sections() -> None:
    scored = pd.DataFrame(
        {
            "setting_score": [80.0, 60.0, 40.0, 20.0],
            "diff_coins": [100, 50, -10, -20],
            "high_setting_score": [1, 1, 0, 0],
            "score_diff_match": [1, 0, 0, 0],
            "minrepo_machine_rating": ["◎", "▲", None, ""],
            "shop_is_event_day": [1, 1, 0, 0],
        }
    )
    lines: list[str] = []
    append_minrepo_rating_sections(lines, scored)
    report = "\n".join(lines)
    assert "## みんレポ評価記号別（全体）" in report
    assert "## みんレポ評価記号別（ハイライト機種のみ）" in report
    assert "## みんレポ評価記号 × 7のつく日" in report


def test_shop_mood_label() -> None:
    assert shop_mood_label(500) == "強（平均+300以上）"
    assert shop_mood_label(-10) == "弱（平均0以下）"
    assert shop_mood_label(100) == "普通"
    assert shop_mood_label(None) == "不明"


def test_append_shop_mood_sections() -> None:
    scored = pd.DataFrame(
        {
            "setting_score": [70.0, 50.0],
            "diff_coins": [100, -50],
            "high_setting_score": [1, 0],
            "score_diff_match": [1, 0],
            "shop_avg_diff": [500.0, -100.0],
            "minrepo_machine_rating": ["◎", None],
        }
    )
    lines: list[str] = []
    append_minrepo_rating_sections(lines, scored)
    append_shop_mood_sections(lines, scored)
    report = "\n".join(lines)
    assert "## 店舗ムード別（みんレポ平均差枚）" in report
    assert "## 店舗ムード × みんレポ評価記号" in report


def test_append_confidence_high_sections() -> None:
    scored = pd.DataFrame(
        {
            "setting_score": [80.0, 40.0, 60.0],
            "diff_coins": [100, -10, 50],
            "high_setting_score": [1, 0, 1],
            "score_diff_match": [1, 0, 0],
            "confidence": ["high", "low", "high"],
            "weekday": ["月", "火", "水"],
            "shop_is_event_day": [1, 0, 0],
            "shop_avg_diff": [400.0, None, 100.0],
            "minrepo_machine_rating": ["◎", None, "▲"],
            "is_minrepo_highlight": [1, 0, 1],
            "minrepo_tail_match": [0, 0, 1],
        }
    )
    lines: list[str] = []
    append_confidence_high_sections(lines, scored)
    report = "\n".join(lines)
    assert "## 信頼度 high のみ" in report
    assert "対象: 2 件" in report
    assert "### みんレポ評価記号別" in report
