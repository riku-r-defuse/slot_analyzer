from __future__ import annotations

from slot_analyzer.setting_sit_goal import (
    apply_goal_to_sit_rules,
    evaluate_sit_goal,
    format_sit_goal_md,
)


PLAY = "super_dome_shinhorikawa"
OTHER = "entertainment_omega_teramachi"


def _marks(n: int, *, hit: bool, reasons: list[str]) -> list[dict]:
    return [{"hit": hit, "reasons": reasons, "features": {}} for _ in range(n)]


def test_goal_no_data_does_not_invent_numbers() -> None:
    board = {
        "shops": [PLAY],
        "per_shop": {PLAY: {"short_name": "新堀川", "days": []}},
    }
    goal = evaluate_sit_goal(board)
    play = goal["play"]
    assert play["status"] == "no_data"
    assert play["judged"] == 0
    assert play["pick_precision"] is None
    assert play["goal_met"] is False
    md = format_sit_goal_md(goal)
    assert "採点なし" in md
    assert "数字は作らない" in md


def test_goal_does_not_mix_shops() -> None:
    board = {
        "shops": [PLAY, OTHER],
        "per_shop": {
            PLAY: {
                "short_name": "新堀川",
                "days": [
                    {
                        "kind": "published",
                        "marks": _marks(8, hit=False, reasons=["島厚(20%)"]),
                    }
                ],
            },
            OTHER: {
                "short_name": "オメガ",
                "days": [
                    {
                        "kind": "published",
                        "marks": _marks(8, hit=True, reasons=["島厚(20%)", "台歴厚"]),
                    }
                ],
            },
        },
    }
    goal = evaluate_sit_goal(board)
    assert goal["play"]["hits"] == 0
    assert goal["play"]["judged"] == 8
    assert goal["shops"][OTHER]["hits"] == 8
    assert goal["play"]["goal_met"] is False
    assert goal["shops"][OTHER]["goal_met"] is True


def test_goal_gate_passes_only_when_stricter_and_better() -> None:
    days = []
    for _ in range(8):
        days.append(
            {
                "kind": "published",
                "marks": [
                    {"hit": False, "reasons": ["島厚(20%)"], "features": {}},
                    {
                        "hit": True,
                        "reasons": ["島厚(20%)", "台歴厚(10%)"],
                        "features": {},
                    },
                ],
            }
        )
    board = {
        "shops": [PLAY],
        "per_shop": {PLAY: {"short_name": "新堀川", "days": days}},
    }
    goal = evaluate_sit_goal(board)
    play = goal["play"]
    assert play["judged"] == 16
    assert play["hits"] == 8
    assert play["pick_precision"] == 0.5
    passed_ids = {d["id"] for d in play["passed_drops"]}
    assert "island_only" in passed_ids
    island = next(d for d in play["passed_drops"] if d["id"] == "island_only")
    assert island["hits"] == 8
    assert island["judged"] == 8
    assert island["precision"] == 1.0
    assert play["max_picks"] is None  # already 50%

    rules = {
        "shops": {
            PLAY: {
                "plain": ["来店本命は座らない"],
                "drop": [{"id": "visit_pick", "plain": "来店本命は座らない"}],
                "prefer": [],
                "max_picks": None,
            }
        }
    }
    merged = apply_goal_to_sit_rules(rules, goal)
    drop_ids = {d["id"] for d in merged["shops"][PLAY]["drop"]}
    assert "island_only" in drop_ids
    assert "visit_pick" in drop_ids


def test_goal_rejects_adding_sits_and_blanket_event_day() -> None:
    days = [
        {
            "kind": "published",
            "marks": _marks(3, hit=True, reasons=["島厚(20%)", "イベント"]),
        }
    ]
    board = {
        "shops": [PLAY],
        "per_shop": {PLAY: {"short_name": "新堀川", "days": days}},
    }
    goal = evaluate_sit_goal(board)
    passed_ids = {d["id"] for d in goal["play"]["passed_drops"]}
    assert "event_day" not in passed_ids
    assert all(d["gate"] == "reject" for d in goal["play"]["trials"])
