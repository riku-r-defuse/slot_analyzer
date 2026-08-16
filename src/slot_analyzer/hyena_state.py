"""ハイエナ通知の重複防止（日次永続化 + cooldown）."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from slot_analyzer.config import CONFIG_DIR

STATE_DIR = CONFIG_DIR.parent / "data" / "hyena" / "state"


def _state_path(shop_key: str, business_date: date) -> Path:
    return STATE_DIR / f"{shop_key}_{business_date.isoformat()}.json"


def _load_payload(shop_key: str, business_date: date) -> dict:
    path = _state_path(shop_key, business_date)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_notified_keys(shop_key: str, business_date: date) -> set[str]:
    payload = _load_payload(shop_key, business_date)
    keys = payload.get("notified_keys")
    if not isinstance(keys, list):
        return set()
    return {str(k) for k in keys}


def load_notified_at(shop_key: str, business_date: date) -> dict[str, datetime]:
    """Return key -> last notified datetime (local naive)."""
    payload = _load_payload(shop_key, business_date)
    raw = payload.get("notified_at") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, datetime] = {}
    for key, value in raw.items():
        try:
            out[str(key)] = datetime.fromisoformat(str(value))
        except ValueError:
            continue
    return out


def _write_payload(shop_key: str, business_date: date, payload: dict) -> None:
    path = _state_path(shop_key, business_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def save_notified_keys(
    shop_key: str,
    business_date: date,
    keys: set[str],
    *,
    notified_at: dict[str, datetime] | None = None,
    notified_snapshot: dict[str, dict[str, int | None]] | None = None,
) -> None:
    existing = _load_payload(shop_key, business_date)
    at_map = notified_at or {}
    snap_map = notified_snapshot or {}
    payload = {
        **existing,
        "shop_key": shop_key,
        "business_date": business_date.isoformat(),
        "notified_keys": sorted(keys),
        "notified_at": {
            key: at_map[key].isoformat(timespec="seconds")
            for key in sorted(at_map)
        },
        "notified_snapshot": snap_map,
    }
    _write_payload(shop_key, business_date, payload)


def load_day_peak_diffs(shop_key: str, business_date: date) -> dict[str, int]:
    """台番 -> 当日観測した差枚の最大値（ウォッチャー蓄積）."""
    payload = _load_payload(shop_key, business_date)
    raw = payload.get("day_peak_diff") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for dai, value in raw.items():
        try:
            out[str(dai)] = int(value)
        except (TypeError, ValueError):
            continue
    return out


def update_day_peak_diffs(
    shop_key: str,
    business_date: date,
    observed: dict[str, int | None],
) -> dict[str, int]:
    """観測差枚で当日ピークを更新して永続化し、更新後マップを返す."""
    existing = _load_payload(shop_key, business_date)
    peaks = load_day_peak_diffs(shop_key, business_date)
    changed = False
    for dai, value in observed.items():
        if value is None:
            continue
        try:
            current = int(value)
        except (TypeError, ValueError):
            continue
        prev = peaks.get(str(dai))
        if prev is None or current > prev:
            peaks[str(dai)] = current
            changed = True
    if changed or "day_peak_diff" not in existing:
        existing = {
            **existing,
            "shop_key": shop_key,
            "business_date": business_date.isoformat(),
            "day_peak_diff": peaks,
        }
        _write_payload(shop_key, business_date, existing)
    return peaks


def load_day_trough_diffs(shop_key: str, business_date: date) -> dict[str, int]:
    """台番 -> 当日観測した差枚の最小値（ウォッチャー蓄積）。"""
    payload = _load_payload(shop_key, business_date)
    raw = payload.get("day_trough_diff") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for dai, value in raw.items():
        try:
            out[str(dai)] = int(value)
        except (TypeError, ValueError):
            continue
    return out


def update_day_trough_diffs(
    shop_key: str,
    business_date: date,
    observed: dict[str, int | None],
) -> dict[str, int]:
    """観測差枚で当日最下点を更新して永続化し、更新後マップを返す."""
    existing = _load_payload(shop_key, business_date)
    troughs = load_day_trough_diffs(shop_key, business_date)
    changed = False
    for dai, value in observed.items():
        if value is None:
            continue
        try:
            current = int(value)
        except (TypeError, ValueError):
            continue
        prev = troughs.get(str(dai))
        if prev is None or current < prev:
            troughs[str(dai)] = current
            changed = True
    if changed or "day_trough_diff" not in existing:
        existing = {
            **existing,
            "shop_key": shop_key,
            "business_date": business_date.isoformat(),
            "day_trough_diff": troughs,
        }
        _write_payload(shop_key, business_date, existing)
    return troughs


def is_in_cooldown(
    key: str,
    *,
    notified_at: dict[str, datetime],
    cooldown_minutes: int,
    now: datetime | None = None,
) -> bool:
    last = notified_at.get(key)
    if last is None:
        return False
    current = now or datetime.now()
    return current < last + timedelta(minutes=cooldown_minutes)


def load_notified_snapshot(shop_key: str, business_date: date) -> dict[str, dict[str, int | None]]:
    payload = _load_payload(shop_key, business_date)
    raw = payload.get("notified_snapshot") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, int | None]] = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        out[str(key)] = {
            "final_game": _as_int_or_none(value.get("final_game")),
            "diff_coins": _as_int_or_none(value.get("diff_coins")),
        }
    return out


def _as_int_or_none(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def hit_notify_snapshot(final_game: int | None, diff_coins: int | None) -> dict[str, int | None]:
    return {"final_game": final_game, "diff_coins": diff_coins}


def notify_state_changed(
    previous: dict[str, int | None] | None,
    current: dict[str, int | None],
    *,
    final_game_delta: int = 15,
    diff_coins_delta: int = 300,
) -> bool:
    """前回通知時と比べて台の状況が変わっていれば再通知する."""
    if not previous:
        return False
    fg_old, fg_new = previous.get("final_game"), current.get("final_game")
    if fg_old is not None and fg_new is not None and abs(fg_new - fg_old) >= final_game_delta:
        return True
    diff_old, diff_new = previous.get("diff_coins"), current.get("diff_coins")
    if diff_old is not None and diff_new is not None and abs(diff_new - diff_old) >= diff_coins_delta:
        return True
    return False


def should_skip_notify(
    key: str,
    *,
    snapshot: dict[str, int | None],
    notified_keys: set[str],
    notified_at: dict[str, datetime],
    notified_snapshot: dict[str, dict[str, int | None]],
    cooldown_minutes: int,
    now: datetime | None = None,
) -> bool:
    """重複通知を抑えつつ、台の状況が動いたら再通知する."""
    current = now or datetime.now()
    if key in notified_keys and key not in notified_at:
        # 旧形式: 日1回キーのみ → 状況変化があれば再通知
        if notify_state_changed(notified_snapshot.get(key), snapshot):
            return False
        return True
    if not is_in_cooldown(
        key,
        notified_at=notified_at,
        cooldown_minutes=cooldown_minutes,
        now=current,
    ):
        return False
    if notify_state_changed(notified_snapshot.get(key), snapshot):
        return False
    return True
