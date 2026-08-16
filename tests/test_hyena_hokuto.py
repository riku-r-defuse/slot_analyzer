from __future__ import annotations

from datetime import date, datetime, timedelta

from slot_analyzer.hyena_rules import clear_hyena_rules_cache, cooldown_minutes, get_machine_cfg
from slot_analyzer.hyena_state import is_in_cooldown, load_notified_keys, save_notified_keys


def test_hokuto_machine_in_rules() -> None:
    clear_hyena_rules_cache()
    cfg = get_machine_cfg("hokuto_tenseisyo2")
    assert cfg is not None
    assert cfg.get("cd_kisyu") == "99120343"
    ids = {r["id"] for r in cfg.get("notify_rules") or []}
    assert "hokuto_final_g_yugu" in ids
    article_ids = {a["id"] for a in cfg.get("articles") or []}
    assert "hokuto_mode_ceiling_abeshi" in article_ids
    assert "hokuto_shutter_discrimination" in article_ids
    partial_ids = {r["id"] for r in cfg.get("partial_rules") or []}
    assert "hokuto_zone256_abeshi180" in partial_ids
    assert "hokuto_shutter_zone_check" in partial_ids


def test_cooldown_minutes_default() -> None:
    clear_hyena_rules_cache()
    assert cooldown_minutes() >= 1


def test_notify_state_changed() -> None:
    from slot_analyzer.hyena_state import (
        hit_notify_snapshot,
        notify_state_changed,
        should_skip_notify,
    )

    prev = hit_notify_snapshot(100, -500)
    assert notify_state_changed(prev, hit_notify_snapshot(120, -500))
    assert not notify_state_changed(prev, hit_notify_snapshot(110, -520))

    now = datetime.now()
    notified_at = {"1:rule": now - timedelta(minutes=5)}
    snap = hit_notify_snapshot(200, -1000)
    assert should_skip_notify(
        "1:rule",
        snapshot=snap,
        notified_keys={"1:rule"},
        notified_at=notified_at,
        notified_snapshot={"1:rule": hit_notify_snapshot(100, -500)},
        cooldown_minutes=30,
        now=now,
    ) is False
    assert should_skip_notify(
        "1:rule",
        snapshot=snap,
        notified_keys={"1:rule"},
        notified_at=notified_at,
        notified_snapshot={"1:rule": hit_notify_snapshot(195, -950)},
        cooldown_minutes=30,
        now=now,
    ) is True

    now = datetime(2026, 7, 18, 12, 0, 0)
    notified_at = {"555:hokuto_final_g_yugu": now - timedelta(minutes=10)}
    assert is_in_cooldown(
        "555:hokuto_final_g_yugu",
        notified_at=notified_at,
        cooldown_minutes=30,
        now=now,
    )
    assert not is_in_cooldown(
        "555:hokuto_final_g_yugu",
        notified_at=notified_at,
        cooldown_minutes=5,
        now=now,
    )


def test_save_load_notified_at(tmp_path, monkeypatch) -> None:
    import slot_analyzer.hyena_state as state

    monkeypatch.setattr(state, "STATE_DIR", tmp_path)
    biz = date(2026, 7, 18)
    keys = {"555:hokuto_final_g_yugu"}
    at = {"555:hokuto_final_g_yugu": datetime(2026, 7, 18, 12, 0, 0)}
    save_notified_keys("super_dome_shinhorikawa", biz, keys, notified_at=at)
    loaded = load_notified_keys("super_dome_shinhorikawa", biz)
    assert loaded == keys
    from slot_analyzer.hyena_state import load_notified_at

    loaded_at = load_notified_at("super_dome_shinhorikawa", biz)
    assert "555:hokuto_final_g_yugu" in loaded_at
