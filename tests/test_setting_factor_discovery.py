from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

import slot_analyzer.setting_factor_discovery as discovery


def _synthetic_shop() -> pd.DataFrame:
    rows = []
    start = date(2026, 1, 1)
    # 8週間。月曜だけ一貫して高ラベル率を上げる。
    for day_index in range(56):
        business_date = start + timedelta(days=day_index)
        weekday = ("月", "火", "水", "木", "金", "土", "日")[
            business_date.weekday()
        ]
        for dai in range(20):
            high = weekday == "月" or (dai == 0)
            rows.append(
                {
                    "shop_key": "shop",
                    "date": business_date,
                    "cd_dai": str(dai),
                    "cd_kisyu": "K",
                    "machine_name": "dummy",
                    "setting_score": 90.0 if high else 30.0,
                    "high_setting_score": 1 if high else 0,
                    "confidence": "high",
                    "weekday": weekday,
                    "days_since_first": day_index,
                    "ptown_visit_day": 0,
                    "shop_is_event_day": 0,
                    "birthday_match": 0,
                    "fg_new": 1 if day_index == 0 else 0,
                    "is_reset": 1 if day_index == 0 else 0,
                    "reset_confidence": "high" if day_index == 0 else "none",
                }
            )
    return pd.DataFrame(rows)


def test_discovers_new_factor_with_explore_holdout(monkeypatch) -> None:
    frame = _synthetic_shop()
    monkeypatch.setattr(discovery, "load_enriched", lambda shop: frame.copy())

    payload = discovery.discover_setting_factors(
        shops=("shop_a", "shop_b"),
        start=date(2026, 1, 1),
        end=date(2026, 2, 25),
        write=False,
    )

    monday = next(
        row for row in payload["screened_factors"] if row["factor_id"] == "weekday_月"
    )
    assert monday["status"] == "cross_shop_candidate"
    assert monday["per_shop"]["shop_a"]["explore"]["lift"] > 1.15
    assert monday["per_shop"]["shop_a"]["holdout"]["lift"] > 1.15
    assert payload["summary"]["interesting"] >= 1


def test_unobserved_ideas_stay_unrunnable(monkeypatch) -> None:
    frame = _synthetic_shop()
    monkeypatch.setattr(discovery, "load_enriched", lambda shop: frame.copy())
    payload = discovery.discover_setting_factors(
        shops=("shop",),
        start=date(2026, 1, 1),
        end=date(2026, 2, 25),
        write=False,
    )
    queue = discovery.factor_queue_candidates(payload)
    maker = next(
        row
        for row in queue
        if row["factor_id"] == "manufacturer_commemoration"
    )
    assert maker["runnable"] is False
    assert maker["kind"] == "feature_spec"
    assert "source_url" in maker["required_data"]
    assert all(row["runnable"] is False for row in queue)
    screened_ids = {row["factor_id"] for row in payload["screened_factors"]}
    assert "reset_day_auto" in screened_ids or "ptown_fg_new" in screened_ids


def test_daily_loop_passes_factor_candidates_without_adoption(monkeypatch) -> None:
    import slot_analyzer.setting_research as research

    captured: dict[str, object] = {}
    monkeypatch.setattr(
        research,
        "assert_label_health",
        lambda **kwargs: {
            "status": "pass",
            "ok": True,
            "allow_research": True,
            "metrics_provisional": False,
        },
    )
    monkeypatch.setattr(
        research,
        "assert_premises",
        lambda **kwargs: {
            "status": "pass",
            "ok": True,
            "failed_premise_ids": [],
            "premises": [],
        },
    )
    monkeypatch.setattr(
        research,
        "discover_setting_factors",
        lambda **kwargs: {
            "summary": {
                "screened": 12,
                "interesting": 1,
                "unmeasurable_ideas": 8,
            }
        },
    )
    factor = {
        "id": "factor_screen_weekday_月",
        "title": "曜日要因: 月",
        "kind": "factor_screen",
        "runnable": False,
        "manual_only": True,
    }
    monkeypatch.setattr(
        research, "factor_queue_candidates", lambda *args, **kwargs: [factor]
    )

    def fake_collect(**kwargs):
        captured["factor_candidates"] = kwargs.get("factor_candidates")
        return []

    monkeypatch.setattr(research, "collect_hypotheses", fake_collect)
    monkeypatch.setattr(research, "invent_premise_test_candidates", lambda gate: [])
    monkeypatch.setattr(research, "_save_yaml_list", lambda *args, **kwargs: None)
    monkeypatch.setattr(research, "_next_actions", lambda *args, **kwargs: [])

    payload = research.run_research_loop(
        start=date(2026, 2, 1),
        end=date(2026, 2, 14),
        shops=("shop",),
        max_hypotheses=1,
        adopt=False,
    )
    assert captured["factor_candidates"] == [factor]
    assert payload["factor_discovery"]["interesting"] == 1
    assert payload["results"] == []
