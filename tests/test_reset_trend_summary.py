from __future__ import annotations

from slot_analyzer.reset_trend_summary import ShopTrendRow, build_shop_trends


def test_build_shop_trends_counts_hint_and_reset() -> None:
    class _Row:
        def __init__(self, shop_key: str, date: str, weekday: str, is_reset: int, conf: str):
            self._data = {
                "shop_key": shop_key,
                "date": date,
                "weekday": weekday,
                "is_reset": is_reset,
                "reset_confidence": conf,
            }

        def __getitem__(self, key: str):
            return self._data[key]

    rows = [
        _Row("shop_a", "2026-08-10", "月", 1, "medium"),
        _Row("shop_a", "2026-08-10", "月", 0, "low"),
        _Row("shop_a", "2026-08-11", "火", 0, "none"),
    ]
    trends = build_shop_trends(rows)
    assert len(trends) == 1
    t: ShopTrendRow = trends[0]
    assert t.total == 3
    assert t.hint == 2
    assert t.reset == 1
    assert t.low == 1
    assert t.medium == 1
    assert t.by_weekday["月"]["hint"] == 2
    assert t.by_weekday["月"]["reset"] == 1
    assert t.by_weekday["火"]["hint"] == 0
