from __future__ import annotations

from slot_analyzer.setting_critique import (
    load_auto_action_queue,
    mark_auto_actions_tried,
    write_auto_action_queue,
)
from slot_analyzer.setting_research import load_research_policy


def test_research_policy_allows_more_daily_hypotheses() -> None:
    pol = load_research_policy()
    assert int(pol.get("max_hypotheses_per_day") or 0) >= 8
    assert int(pol.get("hyp_cooldown_days") or 99) <= 3
    assert int(pol.get("critique_auto_cooldown_days") or 99) <= 2


def test_mark_auto_actions_tried(tmp_path, monkeypatch) -> None:
    import slot_analyzer.setting_critique as crit

    path = tmp_path / "setting_auto_actions.yaml"
    monkeypatch.setattr(crit, "AUTO_ACTION_QUEUE", path)
    monkeypatch.setattr(crit, "REPORT_DIR", tmp_path)
    write_auto_action_queue(
        [
            {
                "kind": "try_hypothesis",
                "hypothesis_id": "metric_prefer_lift",
                "status": "queued",
                "priority": 3,
            },
            {
                "kind": "distrust_headline",
                "hypothesis_id": None,
                "status": "queued",
                "priority": 5,
            },
        ]
    )
    mark_auto_actions_tried({"metric_prefer_lift"})
    actions = load_auto_action_queue()
    by_id = {
        str(a.get("hypothesis_id")): a
        for a in actions
        if a.get("hypothesis_id")
    }
    assert by_id["metric_prefer_lift"]["status"] == "tried"
    assert any(
        a.get("kind") == "distrust_headline" and a.get("status") == "queued"
        for a in actions
    )
