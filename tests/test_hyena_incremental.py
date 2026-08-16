from __future__ import annotations

from datetime import datetime, timedelta

from slot_analyzer.hyena_incremental import (
    DaiListView,
    apply_detail_live_cap,
    format_idle_message,
    plan_detail_fetches,
    update_snapshot_after_poll,
)


def _view(dai: str, g: int | None) -> DaiListView:
    return DaiListView(
        cd_dai=dai,
        machine_name=f"機種{dai}",
        estimated_total_g=g,
        machine_key="hokuto_tenseisyo2",
    )


def test_plan_first_seen_is_live() -> None:
    views = [_view("101", 200)]
    plan = plan_detail_fetches(
        views,
        snapshot={"dais": {}},
        cached_final_game={},
        now=datetime(2026, 7, 22, 12, 0),
    )
    assert plan.live_dai == ["101"]
    assert plan.reuse_dai == []
    assert plan.reasons["101"] == "no_cache"


def test_plan_reuses_when_list_g_stable() -> None:
    now = datetime(2026, 7, 22, 12, 10)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=5)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=5)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 205)],
        snapshot=snapshot,
        cached_final_game={"101": 40},
        now=now,
        list_g_change_min=15,
    )
    assert plan.reuse_dai == ["101"]
    assert plan.live_dai == []
    assert plan.reasons["101"] == "reuse"


def test_plan_live_when_list_g_moves() -> None:
    now = datetime(2026, 7, 22, 12, 10)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=3)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=3)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 230)],
        snapshot=snapshot,
        cached_final_game={"101": 40},
        now=now,
        list_g_change_min=15,
    )
    assert plan.live_dai == ["101"]
    assert plan.reasons["101"] == "list_g_changed"


def test_plan_hot_band_refreshes_sooner() -> None:
    now = datetime(2026, 7, 22, 12, 10)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 400,
                "last_detail_at": (now - timedelta(minutes=7)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=2)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 405)],
        snapshot=snapshot,
        cached_final_game={"101": 120},
        now=now,
        list_g_change_min=15,
        hot_final_g_min=80,
        hot_max_age_minutes=6,
        cache_max_age_minutes=25,
    )
    assert plan.live_dai == ["101"]
    assert plan.reasons["101"] == "hot_band"


def test_idle_instant_at_thirty_seconds() -> None:
    now = datetime(2026, 7, 22, 12, 30)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=4)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(seconds=40)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 200)],
        snapshot=snapshot,
        cached_final_game={"101": 30},
        now=now,
        idle_instant_minutes=0.5,
        idle_early_minutes=3,
        idle_strong_minutes=10,
    )
    assert [v.cd_dai for v in plan.idle_instant] == ["101"]
    assert plan.idle_early == []
    assert plan.idle_strong == []


def test_idle_instant_at_one_minute() -> None:
    now = datetime(2026, 7, 22, 12, 30)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=4)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=2)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 200)],
        snapshot=snapshot,
        cached_final_game={"101": 30},
        now=now,
        idle_instant_minutes=1,
        idle_early_minutes=5,
        idle_strong_minutes=12,
    )
    assert [v.cd_dai for v in plan.idle_instant] == ["101"]
    assert plan.idle_early == []
    assert plan.idle_strong == []


def test_idle_early_at_five_minutes() -> None:
    now = datetime(2026, 7, 22, 12, 30)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=4)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=6)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 200)],
        snapshot=snapshot,
        cached_final_game={"101": 30},
        now=now,
        idle_early_minutes=5,
        idle_strong_minutes=12,
    )
    assert [v.cd_dai for v in plan.idle_early] == ["101"]
    assert plan.idle_strong == []
    assert plan.reuse_dai == ["101"]


def test_idle_strong_at_twelve_minutes() -> None:
    now = datetime(2026, 7, 22, 12, 30)
    snapshot = {
        "dais": {
            "101": {
                "estimated_total_g": 200,
                "last_detail_at": (now - timedelta(minutes=4)).isoformat(
                    timespec="seconds"
                ),
                "stable_since": (now - timedelta(minutes=15)).isoformat(
                    timespec="seconds"
                ),
            }
        }
    }
    plan = plan_detail_fetches(
        [_view("101", 200)],
        snapshot=snapshot,
        cached_final_game={"101": 30},
        now=now,
        idle_early_minutes=5,
        idle_strong_minutes=12,
    )
    assert plan.idle_early == []
    assert [v.cd_dai for v in plan.idle_strong] == ["101"]


def test_update_snapshot_marks_live_fetch() -> None:
    now = datetime(2026, 7, 22, 13, 0)
    snapshot = {"dais": {}}
    dais = update_snapshot_after_poll(
        snapshot,
        [_view("101", 210)],
        fetched_live={"101"},
        now=now,
    )
    assert dais["101"]["estimated_total_g"] == 210
    assert dais["101"]["last_detail_at"] == now.isoformat(timespec="seconds")


def test_format_idle_message_tiers() -> None:
    class _Hit:
        priority = "medium"
        label = "テスト"
        final_game = 100
        rule_id = "t"
        total_g = None

    early = format_idle_message(
        "F-1",
        [_view("196", 1800)],
        business_date="2026-07-22",
        tier="early",
        stable_minutes=5,
        hyena_by_dai={"196": _Hit()},
    )
    strong = format_idle_message(
        "F-1",
        [_view("196", 1800)],
        business_date="2026-07-22",
        tier="strong",
        stable_minutes=12,
        hyena_by_dai={"196": _Hit()},
    )
    instant = format_idle_message(
        "F-1",
        [_view("196", 1800)],
        business_date="2026-07-22",
        tier="instant",
        stable_minutes=1,
        hyena_by_dai={"196": _Hit()},
    )
    assert "早め" in early
    assert "長め" in strong
    assert "座れる" in instant
    assert "厚い" in instant
    assert "196" in early


def test_format_idle_message_hyena_only() -> None:
    class _Hit:
        priority = "high"
        label = "北斗優遇"
        final_game = 452
        rule_id = "hokuto"

    text = format_idle_message(
        "F-1",
        [_view("196", 1800), _view("100", 500)],
        tier="strong",
        stable_minutes=12,
        hyena_by_dai={"196": _Hit()},
    )
    assert "厚い条件" in text
    assert "北斗優遇" in text
    assert "196" in text
    assert "**現在G 452**" in text
    assert "100" not in text
    assert "空き候補のみ" not in text


def test_format_idle_message_empty_when_no_hyena() -> None:
    text = format_idle_message(
        "F-1",
        [_view("100", 500)],
        tier="early",
        hyena_by_dai={},
    )
    assert "ハイエナ可の空きなし" in text
    assert "100" not in text


def test_detail_live_cap_defers_low_priority() -> None:
    live = [f"{i:03d}" for i in range(1, 13)]
    reasons = {d: "list_g_changed" for d in live}
    reasons["001"] = "no_cache"
    reasons["002"] = "hot_band"
    cached = set(live) - {"001"}
    keep, reuse, new_reasons, deferred = apply_detail_live_cap(
        live,
        [],
        reasons,
        cached_dai=cached,
        cap=8,
    )
    assert len(keep) == 8
    assert deferred == 4
    assert "001" in keep  # no_cache 優先
    assert all(d in cached for d in reuse)
    assert all(new_reasons[d].startswith("deferred_cap:") for d in reuse)
